"""
Project 3 — Financial Report Analyzer
Lambda Handler v2 — two-step RAG approach
Step 1: retrieve_and_generate() — natural language questions
Step 2: invoke_model() — format response as structured JSON
"""

import json
import os
import time
import uuid
import boto3

# ── AWS clients ──
region = os.environ.get('AWS_REGION_NAME', 'us-east-1')
s3_client = boto3.client('s3', region_name=region)
bedrock_agent = boto3.client('bedrock-agent', region_name=region)
bedrock_runtime = boto3.client('bedrock-agent-runtime', region_name=region)
bedrock_model = boto3.client('bedrock-runtime', region_name=region)
ssm_client = boto3.client('ssm', region_name=region)
sts_client = boto3.client('sts', region_name=region)

# ── Environment variables ──
S3_BUCKET_NAME    = os.environ.get('S3_BUCKET_NAME')
KNOWLEDGE_BASE_ID = os.environ.get('KNOWLEDGE_BASE_ID')
DATA_SOURCE_ID    = os.environ.get('DATA_SOURCE_ID')
SSM_MODEL_PARAM   = os.environ.get('SSM_MODEL_PARAM')
UPLOAD_EXPIRY     = int(os.environ.get('UPLOAD_EXPIRY_SECONDS', '300'))

# ── Template questions ──
TEMPLATE_QUESTIONS = {
    'earnings_summary': [
        "What is the name of the company and the fiscal year or reporting period covered by this document?",
        "What is the total revenue or net sales for the most recent period?",
        "What is the gross margin percentage?",
        "What is the net income and earnings per share?",
        "What is the free cash flow?",
        "What did management highlight in their commentary or letter to shareholders?",
        "What is the guidance or outlook for the next period?"
    ],
    'risk_factors': [
        "What is the name of the company and the fiscal year or reporting period covered by this document?",
        "What are the main risk factors disclosed in this document?",
        "What are the most significant business risks mentioned?",
        "Are there any new or emerging risks highlighted?"
    ],
    'segment_performance': [
        "What is the name of the company and the fiscal year or reporting period covered by this document?",
        "What are the revenue figures broken down by business segment or product category?",
        "Which business segment had the highest revenue growth?",
        "What is the geographic revenue breakdown by region?"
    ]
}

# ── JSON formatting prompts ──
FORMAT_PROMPTS = {
    'earnings_summary': """Based on the following financial information extracted from a document, 
create a JSON object. Return ONLY the JSON, no other text.

Financial information:
{content}

Required JSON structure:
{{
    "template": "earnings_summary",
    "company": "company name or Unknown",
    "period": "reporting period or Unknown",
    "key_metrics": [
        {{"name": "Revenue", "value": "value", "change": "YoY change or N/A"}},
        {{"name": "Gross Margin", "value": "percentage", "change": "N/A"}},
        {{"name": "Net Income", "value": "value", "change": "N/A"}},
        {{"name": "EPS", "value": "value", "change": "N/A"}},
        {{"name": "Free Cash Flow", "value": "value", "change": "N/A"}}
    ],
    "management_commentary": "key points from management",
    "guidance": "next period guidance or Not provided",
    "summary": "2-3 sentence summary"
}}""",

    'risk_factors': """Based on the following risk information extracted from a document,
create a JSON object. Return ONLY the JSON, no other text.

Risk information:
{content}

Required JSON structure:
{{
    "template": "risk_factors",
    "company": "company name or Unknown",
    "period": "reporting period or Unknown",
    "risk_factors": [
        {{"category": "category", "description": "description", "severity": "High|Medium|Low"}},
        {{"category": "category", "description": "description", "severity": "High|Medium|Low"}}
    ],
    "top_risk": "most significant risk in one sentence",
    "summary": "2-3 sentence overview"
}}""",

    'segment_performance': """Based on the following segment information extracted from a document,
create a JSON object. Return ONLY the JSON, no other text.

Segment information:
{content}

Required JSON structure:
{{
    "template": "segment_performance",
    "company": "company name or Unknown",
    "period": "reporting period or Unknown",
    "segments": [
        {{"name": "segment", "revenue": "value", "growth": "growth %", "margin": "N/A"}},
        {{"name": "segment", "revenue": "value", "growth": "growth %", "margin": "N/A"}}
    ],
    "best_performing": "best segment name",
    "worst_performing": "worst segment name",
    "summary": "2-3 sentence overview"
}}"""
}


def get_model_id() -> str:
    """Read model ID from SSM."""
    response = ssm_client.get_parameter(Name=SSM_MODEL_PARAM)
    return response['Parameter']['Value']


def get_model_arn(model_id: str) -> str:
    """Construct correct model ARN for RetrieveAndGenerate."""
    account_id = sts_client.get_caller_identity()['Account']
    if model_id.startswith('us.') or model_id.startswith('eu.') or model_id.startswith('ap.'):
        return f"arn:aws:bedrock:{region}:{account_id}:inference-profile/{model_id}"
    return f"arn:aws:bedrock:{region}::foundation-model/{model_id}"


def success_response(body: dict) -> dict:
    return {
        'statusCode': 200,
        'headers': {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'},
        'body': json.dumps(body)
    }


def error_response(status_code: int, message: str) -> dict:
    return {
        'statusCode': status_code,
        'headers': {'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*'},
        'body': json.dumps({'error': message})
    }


def handle_upload(body: dict) -> dict:
    """Generate presigned URL for direct S3 upload."""
    t0 = time.time()
    try:
        filename = body.get('filename', 'document.pdf')
        content_type = body.get('content_type', 'application/pdf')
        s3_key = f"uploads/{uuid.uuid4()}/{filename}"
        presigned_url = s3_client.generate_presigned_url(
            'put_object',
            Params={'Bucket': S3_BUCKET_NAME, 'Key': s3_key, 'ContentType': content_type},
            ExpiresIn=UPLOAD_EXPIRY
        )
        print(f"TIMING: presigned URL in {time.time()-t0:.2f}s")
        return success_response({'presigned_url': presigned_url, 's3_key': s3_key, 'expires_in': UPLOAD_EXPIRY})
    except Exception as e:
        return error_response(500, f"Failed to generate upload URL: {str(e)}")


def handle_start_ingestion(body: dict) -> dict:
    """Start KB ingestion job."""
    t0 = time.time()
    try:
        response = bedrock_agent.start_ingestion_job(
            knowledgeBaseId=KNOWLEDGE_BASE_ID,
            dataSourceId=DATA_SOURCE_ID
        )
        job_id = response['ingestionJob']['ingestionJobId']
        status = response['ingestionJob']['status']
        print(f"TIMING: ingestion started in {time.time()-t0:.2f}s, job_id={job_id}")
        return success_response({'job_id': job_id, 'status': status})
    except Exception as e:
        return error_response(500, f"Failed to start ingestion: {str(e)}")


def handle_check_status(body: dict) -> dict:
    """Check ingestion job status."""
    t0 = time.time()
    try:
        job_id = body.get('job_id')
        if not job_id:
            return error_response(400, 'job_id is required')
        response = bedrock_agent.get_ingestion_job(
            knowledgeBaseId=KNOWLEDGE_BASE_ID,
            dataSourceId=DATA_SOURCE_ID,
            ingestionJobId=job_id
        )
        job = response['ingestionJob']
        stats = job.get('statistics', {})
        print(f"TIMING: status check in {time.time()-t0:.2f}s, status={job['status']}")
        return success_response({
            'job_id': job_id,
            'status': job['status'],
            'documents_scanned': stats.get('numberOfDocumentsScanned', 0),
            'documents_indexed': stats.get('numberOfNewDocumentsIndexed', 0),
            'documents_failed': stats.get('numberOfDocumentsFailed', 0)
        })
    except Exception as e:
        return error_response(500, f"Failed to check status: {str(e)}")


def handle_generate(body: dict) -> dict:
    """Two-step RAG: retrieve answers then format as JSON."""
    t0 = time.time()
    try:
        template = body.get('template', 'earnings_summary')
        if template not in TEMPLATE_QUESTIONS:
            return error_response(400, f"Unknown template: {template}")

        model_id = get_model_id()
        model_arn = get_model_arn(model_id)

        # Step 1: Ask natural language questions via retrieve_and_generate
        questions = TEMPLATE_QUESTIONS[template]
        answers = []
        citations = []

        for question in questions:
            t1 = time.time()
            response = bedrock_runtime.retrieve_and_generate(
                input={'text': question},
                retrieveAndGenerateConfiguration={
                    'type': 'KNOWLEDGE_BASE',
                    'knowledgeBaseConfiguration': {
                        'knowledgeBaseId': KNOWLEDGE_BASE_ID,
                        'modelArn': model_arn,
                        'retrievalConfiguration': {
                            'vectorSearchConfiguration': {'numberOfResults': 5}
                        }
                    }
                }
            )
            answer = response['output']['text']
            answers.append(f"Q: {question}\nA: {answer}")
            print(f"TIMING: question answered in {time.time()-t1:.2f}s")

            # Collect citations
            for citation in response.get('citations', []):
                for ref in citation.get('retrievedReferences', []):
                    citations.append({
                        'text': ref.get('content', {}).get('text', '')[:150],
                        'source': ref.get('location', {}).get('s3Location', {}).get('uri', '')
                    })

        combined = "\n\n".join(answers)
        print(f"TIMING: all questions answered in {time.time()-t0:.2f}s")

        # Step 2: Format as structured JSON via invoke_model
        t2 = time.time()
        format_prompt = FORMAT_PROMPTS[template].format(content=combined)
        format_response = bedrock_model.invoke_model(
            modelId=model_id,
            body=json.dumps({
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": 2000,
                "temperature": 0.1,
                "messages": [{"role": "user", "content": format_prompt}]
            }),
            contentType='application/json',
            accept='application/json'
        )
        raw_json = json.loads(format_response['body'].read())['content'][0]['text']
        print(f"TIMING: JSON formatting in {time.time()-t2:.2f}s")

        # Parse JSON
        try:
            clean = raw_json.strip()
            if clean.startswith('```'):
                clean = clean.split('```')[1]
                if clean.startswith('json'):
                    clean = clean[4:]
            analysis = json.loads(clean.strip())
        except json.JSONDecodeError:
            analysis = {'template': template, 'raw_text': raw_json, 'parse_error': True}

        print(f"TIMING: total generate {time.time()-t0:.2f}s")
        return success_response({
            'analysis': analysis,
            'citations': citations[:5],
            'template': template
        })

    except Exception as e:
        print(f"Error: {str(e)}")
        return error_response(500, f"Failed to generate analysis: {str(e)}")


def lambda_handler(event, context):
    """Main entry point — routes by path and action."""
    t0 = time.time()
    try:
        path = event.get('path', '')
        body = json.loads(event.get('body', '{}') or '{}')
        print(f"Request: path={path}, action={body.get('action', 'N/A')}")

        if path == '/upload':
            return handle_upload(body)
        elif path == '/analyze':
            action = body.get('action')
            if action == 'start':
                return handle_start_ingestion(body)
            elif action == 'status':
                return handle_check_status(body)
            elif action == 'generate':
                return handle_generate(body)
            else:
                return error_response(400, f"Unknown action: {action}")
        else:
            return error_response(404, f"Unknown path: {path}")
    except Exception as e:
        return error_response(500, str(e))
    finally:
        print(f"TIMING: total handler {time.time()-t0:.2f}s")
