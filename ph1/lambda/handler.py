"""
Project 3 — Financial Report Analyzer
Lambda Handler — presigned URL generation + KB ingestion + RAG analysis
Single Lambda, action-based routing
"""

import json
import os
import time
import uuid
import boto3
from datetime import datetime, timezone

# ── AWS clients ──
region = os.environ.get('AWS_REGION_NAME', 'us-east-1')
s3_client = boto3.client('s3', region_name=region)
bedrock_agent = boto3.client('bedrock-agent', region_name=region)
bedrock_runtime = boto3.client('bedrock-agent-runtime', region_name=region)
ssm_client = boto3.client('ssm', region_name=region)

# ── Environment variables ──
S3_BUCKET_NAME     = os.environ.get('S3_BUCKET_NAME')
KNOWLEDGE_BASE_ID  = os.environ.get('KNOWLEDGE_BASE_ID')
DATA_SOURCE_ID     = os.environ.get('DATA_SOURCE_ID')
SSM_MODEL_PARAM    = os.environ.get('SSM_MODEL_PARAM')
UPLOAD_EXPIRY      = int(os.environ.get('UPLOAD_EXPIRY_SECONDS', '300'))

# ── Template prompts ──
TEMPLATES = {
    'earnings_summary': """
You are a financial analyst. Analyze this financial document and provide a structured response.
Return ONLY a valid JSON object with this exact structure:
{
    "template": "earnings_summary",
    "company": "company name or Unknown",
    "period": "reporting period or Unknown",
    "key_metrics": [
        {"name": "Revenue", "value": "value with units", "change": "YoY change or N/A"},
        {"name": "Gross Margin", "value": "percentage", "change": "YoY change or N/A"},
        {"name": "Net Income", "value": "value with units", "change": "YoY change or N/A"},
        {"name": "EPS", "value": "value", "change": "YoY change or N/A"},
        {"name": "Free Cash Flow", "value": "value with units", "change": "YoY change or N/A"}
    ],
    "management_commentary": "2-3 sentences on what management highlighted",
    "guidance": "next period guidance if available or Not provided",
    "summary": "3-4 sentence executive summary of the earnings"
}
Return only the JSON object, no other text.
""",
    'risk_factors': """
You are a financial analyst. Analyze the risk factors in this financial document.
Return ONLY a valid JSON object with this exact structure:
{
    "template": "risk_factors",
    "company": "company name or Unknown",
    "period": "reporting period or Unknown",
    "risk_factors": [
        {"category": "risk category", "description": "brief description", "severity": "High|Medium|Low"},
        {"category": "risk category", "description": "brief description", "severity": "High|Medium|Low"}
    ],
    "top_risk": "the single most significant risk in one sentence",
    "summary": "2-3 sentence overview of the risk landscape"
}
Return only the JSON object, no other text.
""",
    'segment_performance': """
You are a financial analyst. Analyze the business segment performance in this financial document.
Return ONLY a valid JSON object with this exact structure:
{
    "template": "segment_performance",
    "company": "company name or Unknown",
    "period": "reporting period or Unknown",
    "segments": [
        {"name": "segment name", "revenue": "revenue value with units", "growth": "YoY growth percentage", "margin": "margin if available or N/A"},
        {"name": "segment name", "revenue": "revenue value with units", "growth": "YoY growth percentage", "margin": "margin if available or N/A"}
    ],
    "best_performing": "name of best performing segment",
    "worst_performing": "name of worst performing segment",
    "summary": "2-3 sentence overview of segment performance"
}
Return only the JSON object, no other text.
"""
}


def get_model_arn() -> str:
    """Read model ID from SSM and construct model ARN."""
    t0 = time.time()
    response = ssm_client.get_parameter(Name=SSM_MODEL_PARAM)
    model_id = response['Parameter']['Value']
    print(f"TIMING: SSM read took {time.time()-t0:.2f}s")
    return f"arn:aws:bedrock:{region}::foundation-model/{model_id}"


def success_response(body: dict) -> dict:
    return {
        'statusCode': 200,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*'
        },
        'body': json.dumps(body)
    }


def error_response(status_code: int, message: str) -> dict:
    return {
        'statusCode': status_code,
        'headers': {
            'Content-Type': 'application/json',
            'Access-Control-Allow-Origin': '*'
        },
        'body': json.dumps({'error': message})
    }


def handle_upload(body: dict) -> dict:
    """Generate presigned URL for direct S3 upload."""
    t0 = time.time()
    try:
        filename = body.get('filename', 'document.pdf')
        content_type = body.get('content_type', 'application/pdf')

        # Generate unique S3 key
        s3_key = f"uploads/{uuid.uuid4()}/{filename}"

        # Generate presigned URL for PUT
        presigned_url = s3_client.generate_presigned_url(
            'put_object',
            Params={
                'Bucket': S3_BUCKET_NAME,
                'Key': s3_key,
                'ContentType': content_type
            },
            ExpiresIn=UPLOAD_EXPIRY
        )

        print(f"TIMING: presigned URL generated in {time.time()-t0:.2f}s")
        return success_response({
            'presigned_url': presigned_url,
            's3_key': s3_key,
            'expires_in': UPLOAD_EXPIRY
        })

    except Exception as e:
        print(f"Error generating presigned URL: {str(e)}")
        return error_response(500, f"Failed to generate upload URL: {str(e)}")


def handle_start_ingestion(body: dict) -> dict:
    """Start KB ingestion job for uploaded document."""
    t0 = time.time()
    try:
        response = bedrock_agent.start_ingestion_job(
            knowledgeBaseId=KNOWLEDGE_BASE_ID,
            dataSourceId=DATA_SOURCE_ID
        )
        job_id = response['ingestionJob']['ingestionJobId']
        status = response['ingestionJob']['status']

        print(f"TIMING: ingestion started in {time.time()-t0:.2f}s, job_id={job_id}")
        return success_response({
            'job_id': job_id,
            'status': status,
            'message': 'Ingestion job started'
        })

    except Exception as e:
        print(f"Error starting ingestion: {str(e)}")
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
        status = job['status']
        stats = job.get('statistics', {})

        print(f"TIMING: status check took {time.time()-t0:.2f}s, status={status}")
        return success_response({
            'job_id': job_id,
            'status': status,
            'documents_scanned': stats.get('numberOfDocumentsScanned', 0),
            'documents_indexed': stats.get('numberOfNewDocumentsIndexed', 0),
            'documents_failed': stats.get('numberOfDocumentsFailed', 0)
        })

    except Exception as e:
        print(f"Error checking status: {str(e)}")
        return error_response(500, f"Failed to check status: {str(e)}")


def handle_generate(body: dict) -> dict:
    """Run RAG analysis using RetrieveAndGenerate."""
    t0 = time.time()
    try:
        template = body.get('template', 'earnings_summary')
        if template not in TEMPLATES:
            return error_response(400, f"Unknown template: {template}")

        prompt = TEMPLATES[template]
        model_arn = get_model_arn()

        print(f"TIMING: calling retrieve_and_generate with template={template}")
        response = bedrock_runtime.retrieve_and_generate(
            input={'text': prompt},
            retrieveAndGenerateConfiguration={
                'type': 'KNOWLEDGE_BASE',
                'knowledgeBaseConfiguration': {
                    'knowledgeBaseId': KNOWLEDGE_BASE_ID,
                    'modelArn': model_arn,
                    'retrievalConfiguration': {
                        'vectorSearchConfiguration': {
                            'numberOfResults': 10
                        }
                    }
                }
            }
        )

        raw_text = response['output']['text']
        print(f"TIMING: retrieve_and_generate took {time.time()-t0:.2f}s")

        # Parse JSON response
        try:
            # Clean response — remove markdown code blocks if present
            clean_text = raw_text.strip()
            if clean_text.startswith('```'):
                clean_text = clean_text.split('```')[1]
                if clean_text.startswith('json'):
                    clean_text = clean_text[4:]
            analysis = json.loads(clean_text.strip())
        except json.JSONDecodeError:
            print(f"JSON parse failed — returning raw text")
            analysis = {
                'template': template,
                'raw_text': raw_text,
                'parse_error': True
            }

        # Extract citations
        citations = []
        for citation in response.get('citations', []):
            for ref in citation.get('retrievedReferences', []):
                location = ref.get('location', {})
                s3_loc = location.get('s3Location', {})
                citations.append({
                    'text': ref.get('content', {}).get('text', '')[:200],
                    'source': s3_loc.get('uri', 'Unknown')
                })

        print(f"TIMING: total generate took {time.time()-t0:.2f}s")
        return success_response({
            'analysis': analysis,
            'citations': citations[:5],  # top 5 citations
            'template': template
        })

    except Exception as e:
        print(f"Error generating analysis: {str(e)}")
        return error_response(500, f"Failed to generate analysis: {str(e)}")


def lambda_handler(event, context):
    """Main Lambda entry point — routes by path and action."""
    t0 = time.time()
    try:
        path = event.get('path', '')
        body = json.loads(event.get('body', '{}') or '{}')

        print(f"Request: path={path}, action={body.get('action', 'N/A')}")

        # ── /upload endpoint ──
        if path == '/upload':
            return handle_upload(body)

        # ── /analyze endpoint ──
        elif path == '/analyze':
            action = body.get('action')

            if action == 'start':
                return handle_start_ingestion(body)
            elif action == 'status':
                return handle_check_status(body)
            elif action == 'generate':
                return handle_generate(body)
            else:
                return error_response(400, f"Unknown action: {action}. Use start|status|generate")

        else:
            return error_response(404, f"Unknown path: {path}")

    except Exception as e:
        print(f"Unhandled error: {str(e)}")
        return error_response(500, str(e))

    finally:
        print(f"TIMING: total handler took {time.time()-t0:.2f}s")
