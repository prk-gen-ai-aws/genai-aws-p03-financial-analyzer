# Financial Report Analyzer
Serverless financial report analyzer with RAG on AWS — powered by Amazon Bedrock Knowledge Base and S3 Vectors.

Upload any financial PDF (10-K, 10-Q, earnings release) and get instant AI-powered analysis — key metrics, risk factors, and segment performance — all in one click.

Real-world use case: financial analysts, investors, and researchers who need to quickly extract structured insights from lengthy financial documents without reading hundreds of pages manually.

**For educational purposes only — this tool does not constitute financial or investment advice.**

[View on GitHub](https://github.com/prk-gen-ai-aws/genai-aws-p03-financial-analyzer)

---

## How It Works

1. You upload a financial PDF — it is stored securely in Amazon S3 via a presigned URL (file never passes through Lambda)
2. Amazon Bedrock Knowledge Base reads the PDF, extracts text, splits it into semantic chunks, and generates vector embeddings using Amazon Titan Embed V2
3. Embeddings are stored in Amazon S3 Vectors — a cost-effective vector store (90% cheaper than OpenSearch Serverless)
4. You click Analyze — Lambda sends targeted natural language questions to the Knowledge Base
5. The KB retrieves the most relevant chunks and Amazon Bedrock (Claude Haiku 4.5) generates grounded answers
6. A second Bedrock call formats the answers into structured JSON — key metrics, risk categories, segment tables
7. All 3 analyses (Earnings Summary, Risk Factors, Segment Performance) run automatically in one click

The AI model ID is stored in AWS SSM Parameter Store — upgrade the model by changing one parameter, no code changes needed.

Note: The Streamlit app runs locally on your machine. Only the backend (Lambda, API Gateway, S3, S3 Vectors, Bedrock KB, SSM) runs in AWS.

Note: Document indexing typically takes 30 seconds for short documents and 3-5 minutes for full 10-K annual reports.

Note: Within the same browser session, re-analyzing the same document skips re-indexing automatically.

---

## Why RAG vs Direct Summarization

Direct summarization (P01 approach): sends first 15 pages to Bedrock — misses 90% of a 200-page 10-K, cannot answer specific questions, no citations.

RAG approach (this project): full document indexed into vector store — retrieves only relevant chunks per question, answers specific financial questions, cites source passages.

---

## Architecture

Architecture diagram: ph1/docs/architecture-ph1.png

Components:
- Streamlit (local) uploads PDF via presigned URL directly to S3
- Lambda generates presigned URL for direct S3 PUT
- Bedrock Knowledge Base ingests S3 document — chunks, embeds, stores in S3 Vectors
- Lambda polls ingestion status until COMPLETE
- Lambda sends natural language questions to KB via RetrieveAndGenerate
- Bedrock retrieves relevant chunks and Claude Haiku generates grounded answers
- Lambda calls invoke_model to format answers as structured JSON
- Streamlit renders results as metric cards, risk tables, segment breakdown

Note: Bedrock Knowledge Base and DataSource are created via AWS CLI post-deployment due to a CloudFormation schema gap for S3_VECTORS storage type. All other infrastructure is CloudFormation.

Note: S3 Vectors index created with nonFilterableMetadataKeys for AMAZON_BEDROCK_TEXT and AMAZON_BEDROCK_METADATA to support text chunks larger than 2KB.

---

## Project Structure

    genai-aws-p03-financial-analyzer/
    ph1/                         <- phase 1
      app/                       <- Streamlit UI (runs locally)
        main.py                  <- chat app entry point
        requirements.txt         <- app dependencies
      lambda/                    <- Lambda function code
        handler.py               <- RAG orchestrator (upload + ingest + generate)
        requirements.txt         <- Lambda dependencies
        package/                 <- gitignored (build artifacts)
        handler.zip              <- gitignored (deployment package)
      IaC/
        cloudformation/          <- CloudFormation IaC
      sample-documents/          <- guidance on obtaining financial PDFs
      docs/                      <- architecture diagrams
    README.md
    VERSIONS.md
    .gitignore
    .env.example
    .streamlit/
      config.toml                <- project root level, sets 10MB upload limit

---

## Tech Stack

- Frontend: Streamlit (Python) - runs locally on your machine
- API: Amazon API Gateway (REST) - two endpoints: /upload and /analyze
- Compute: AWS Lambda (Python 3.12)
- AI: Amazon Bedrock - Claude Haiku 4.5
- Embeddings: Amazon Titan Embed V2 (1024 dimensions)
- Knowledge Base: Amazon Bedrock Knowledge Base (semantic chunking)
- Vector Store: Amazon S3 Vectors (PAY_PER_REQUEST)
- Document Storage: Amazon S3 (private, AES256, 7-day lifecycle)
- Config: AWS SSM Parameter Store
- IaC: CloudFormation (primary) + AWS CLI (KB and DataSource)
- Language: Python 3.12

---

## Prerequisites

- AWS account with CLI configured (aws configure)
- Python 3.12+
- The repo includes .env.example at the root - copy it to .env after deployment and fill in your values
- First-time Bedrock activation (one-time per AWS account):
  Go to AWS Console -> Amazon Bedrock -> Playgrounds -> Chat
  Select Claude Haiku 4.5 -> send any message
  This activates your account for Anthropic models
- First-time Titan Embed activation:
  Go to AWS Console -> Amazon Bedrock -> Model access
  Enable Amazon Titan Embed Text V2

---

## Fork and Deploy - Complete Guide

If you are forking this repo and deploying to your own AWS account, follow these steps in order.

### Before you start

Step 1 - Create and activate a Python virtual environment:

    python3 -m venv .venv
    source .venv/bin/activate

Step 2 - Install app dependencies:

    pip install -r ph1/app/requirements.txt

---

### Deploy Infrastructure with CloudFormation

Step 1 - Deploy the CF stack:

    aws cloudformation deploy \
      --template-file ph1/IaC/cloudformation/template.yaml \
      --stack-name p03-ph1-fin-anlzr-dev \
      --parameter-overrides \
        AccountSuffix=<last-4-digits-of-your-account-id> \
        DeploymentVersion=v1 \
      --capabilities CAPABILITY_NAMED_IAM \
      --region us-east-1

Step 2 - Get stack outputs:

    aws cloudformation describe-stacks --stack-name p03-ph1-fin-anlzr-dev --query Stacks[0].Outputs --output table

Step 3 - Create S3 Vectors index with nonFilterableMetadataKeys:

Note: The CF stack creates the vector bucket but not the index with the correct metadata config.
Delete the CF-created index and recreate with proper configuration:

    aws s3vectors delete-index \
      --vector-bucket-name <VectorBucketName from outputs> \
      --index-name <VectorIndexName from outputs> \
      --region us-east-1

    aws s3vectors create-index \
      --vector-bucket-name <VectorBucketName from outputs> \
      --index-name <VectorIndexName from outputs> \
      --data-type float32 \
      --dimension 1024 \
      --distance-metric cosine \
      --metadata-configuration '{"nonFilterableMetadataKeys":["AMAZON_BEDROCK_TEXT","AMAZON_BEDROCK_METADATA"]}' \
      --region us-east-1

Step 4 - Create Bedrock Knowledge Base via CLI:

    aws bedrock-agent create-knowledge-base \
      --name "<your-kb-name>" \
      --role-arn "<KnowledgeBaseRoleArn from outputs>" \
      --knowledge-base-configuration '{"type":"VECTOR","vectorKnowledgeBaseConfiguration":{"embeddingModelArn":"arn:aws:bedrock:us-east-1::foundation-model/amazon.titan-embed-text-v2:0","embeddingModelConfiguration":{"bedrockEmbeddingModelConfiguration":{"dimensions":1024,"embeddingDataType":"FLOAT32"}}}}' \
      --storage-configuration '{"type":"S3_VECTORS","s3VectorsConfiguration":{"vectorBucketArn":"<VectorBucketArn from outputs>","indexArn":"<VectorIndexArn from outputs>"}}' \
      --region us-east-1 \
      --query "knowledgeBase.{id:knowledgeBaseId,status:status}"

Note the knowledgeBaseId from the output.

Step 5 - Create DataSource via CLI:

    aws bedrock-agent create-data-source \
      --knowledge-base-id <knowledgeBaseId from Step 4> \
      --name "<your-datasource-name>" \
      --data-source-configuration '{"type":"S3","s3Configuration":{"bucketArn":"<S3BucketArn from outputs>"}}' \
      --vector-ingestion-configuration '{"chunkingConfiguration":{"chunkingStrategy":"SEMANTIC","semanticChunkingConfiguration":{"maxTokens":300,"bufferSize":1,"breakpointPercentileThreshold":95}}}' \
      --region us-east-1 \
      --query "dataSource.{id:dataSourceId,status:status}"

Note the dataSourceId from the output.

Step 6 - Update CF stack with KB and DataSource IDs:

    aws cloudformation deploy \
      --template-file ph1/IaC/cloudformation/template.yaml \
      --stack-name p03-ph1-fin-anlzr-dev \
      --parameter-overrides \
        AccountSuffix=<last-4-digits-of-your-account-id> \
        DeploymentVersion=v1 \
        KnowledgeBaseId=<knowledgeBaseId from Step 4> \
        DataSourceId=<dataSourceId from Step 5> \
      --capabilities CAPABILITY_NAMED_IAM \
      --region us-east-1

Step 7 - Deploy Lambda code:

    mkdir -p ph1/lambda/package/
    cp ph1/lambda/handler.py ph1/lambda/package/
    pip install -r ph1/lambda/requirements.txt -t ph1/lambda/package/
    cd ph1/lambda/package && zip -r ../handler.zip . && cd ../../..
    # Use LambdaFunctionName from stack outputs
    aws lambda update-function-code --function-name <LambdaFunctionName> --zip-file fileb://ph1/lambda/handler.zip --region us-east-1

Step 8 - Configure environment:

    cp .env.example .env

Edit .env and fill in:
- API_GATEWAY_URL: from stack outputs (ApiGatewayUrl)
- UPLOAD_URL: from stack outputs (UploadUrl)
- S3_BUCKET_NAME: from stack outputs (S3BucketName)
- KNOWLEDGE_BASE_ID: knowledgeBaseId from Step 4
- DATA_SOURCE_ID: dataSourceId from Step 5

---

### Run the App

    source .venv/bin/activate
    streamlit run ph1/app/main.py

Note: Upload limit is set to 10MB via .streamlit/config.toml at project root.

---

## Sample Documents

Ready-to-use guidance is in ph1/sample-documents/

Financial PDFs are not included in this repo due to copyright. Download from:
- Company investor relations pages (Apple: investor.apple.com)
- SEC EDGAR full-text search: efts.sec.gov/LATEST/search-index

Recommended test documents:
- Short earnings press release (~10 pages): indexes in ~30 seconds
- Quarterly 10-Q (~50 pages): indexes in ~60-90 seconds
- Annual 10-K (~200 pages): indexes in ~3-5 minutes

---

## Cost Estimate

All components are serverless - you pay only for what you use.

- Amazon Bedrock Knowledge Base ingestion: approx USD 0.02-0.03 per 200-page 10-K
- Amazon Titan Embed V2: approx USD 0.01 per full 10-K ingestion
- Amazon Bedrock (Claude Haiku 4.5): approx USD 0.01-0.02 per full analysis (3 templates)
- Amazon S3 Vectors: negligible for development usage
- AWS Lambda: Free tier covers development usage
- API Gateway: Free tier covers development usage
- Amazon S3: less than USD 0.01 per month (7-day lifecycle auto-deletes documents)
- SSM Parameter Store: Free (standard tier)
- Total per full analysis run (development): approx USD 0.03-0.05
- Total (development): less than USD 2.00 per month with daily testing

---

## Things to Consider at Scale

Security:
- Add Amazon Cognito for user authentication
- VPC endpoints to keep Bedrock and S3 Vectors traffic off the public internet
- Encrypt S3 bucket with customer-managed KMS key
- Never store documents containing PII

Scalability:
- Separate Knowledge Bases per tenant for data isolation
- Lambda reserved concurrency to prevent runaway costs
- Request Bedrock throughput quota increases for high-volume workloads
- S3 Vectors auto-scales with PAY_PER_REQUEST billing

High Availability:
- Multi-region deployment for disaster recovery
- Lambda retry with exponential backoff
- SQS for async ingestion decoupling

Cost:
- Session cache prevents redundant re-indexing (implemented in ph1)
- Document TTL auto-expires old data (7-day S3 lifecycle)
- Prompt caching for repeated analysis patterns
- Use smaller documents for development testing

Performance:
- Async ingestion via SQS for better UX (no polling wait)
- Streaming responses via API Gateway WebSocket
- Increase numberOfResults for better metric extraction on dense financial tables

Compliance:
- This tool is for educational purposes only
- Never use for actual investment decisions
- Implement audit logging for enterprise use
- Follow data retention policies for financial documents

---

## AWS Documentation References

- Amazon Bedrock Knowledge Base: https://docs.aws.amazon.com/bedrock/latest/userguide/knowledge-base.html
- Amazon S3 Vectors: https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-vectors.html
- Amazon Titan Embed V2: https://docs.aws.amazon.com/bedrock/latest/userguide/titan-embedding-models.html
- AWS Lambda: https://docs.aws.amazon.com/lambda/latest/dg/welcome.html
- Amazon API Gateway: https://docs.aws.amazon.com/apigateway/latest/developerguide/welcome.html
- AWS SSM Parameter Store: https://docs.aws.amazon.com/systems-manager/latest/userguide/systems-manager-parameter-store.html
- Terraform AWS Provider: https://registry.terraform.io/providers/hashicorp/aws/latest/docs

---

## Version History

See VERSIONS.md for details on phase history and changes.

---

> Part of an ongoing series exploring Gen AI on AWS - applying real-world architecture patterns from serverless foundations to multi-agent agentic systems.
>
> Browse all projects: https://github.com/prk-gen-ai-aws
