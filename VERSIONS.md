# Version History

## ph1 (Current)
- Serverless RAG pipeline using Bedrock Knowledge Base + S3 Vectors
- CloudFormation provisions all infrastructure except KB and DataSource (created via CLI)
- Two API endpoints: POST /upload (presigned URL) and POST /analyze (ingest + RAG)
- All 3 analyses run in one click: Earnings Summary, Risk Factors, Segment Performance
- Session cache prevents redundant re-indexing within same browser session
- Semantic chunking (300 tokens) for better financial document understanding

## Known Limitations (ph1)

1. Financial table extraction:
   - Dense numerical tables (Gross Margin, EPS, Net Income, FCF) may show Unknown
   - Root cause: Semantic chunking splits tables mid-row, losing numerical context
   - Reference: docs.aws.amazon.com/bedrock/latest/userguide/kb-chunking.html

2. Hierarchical chunking not used:
   - AWS explicitly states hierarchical chunking is not recommended with S3 Vectors
   - Reference: docs.aws.amazon.com/bedrock/latest/userguide/kb-chunking.html

## ph2 Roadmap

1. Smart Parsing — FM pre-processes PDF tables before chunking
   - Fixes BOTH known limitations: financial metrics (Gross Margin, EPS, FCF) AND segment performance tables
   - Root cause: default Bedrock parser is text-only and cannot extract PDF tables
   - Fix: parsingConfiguration with BEDROCK_FOUNDATION_MODEL (Claude Sonnet) or BDA
   - Reference: docs.aws.amazon.com/bedrock/latest/userguide/kb-advanced-parsing.html
   - Cost impact: approx USD 2-4 per full 10-K ingestion (vs USD 0.02-0.03 in ph1)

2. Chat Q&A on indexed document — ask follow-up questions after analysis

3. Multi-document comparison — compare two 10-K reports side by side

## Key Design Decisions
- S3 Vectors over OpenSearch Serverless: 90% cost reduction, no always-on charges
- nonFilterableMetadataKeys for AMAZON_BEDROCK_TEXT: supports chunks larger than 2KB
- Two-step RAG: retrieve_and_generate for natural language, invoke_model for JSON formatting
- Presigned URL for upload: bypasses Lambda payload limits, handles large PDFs efficiently
- Async ingestion polling: API Gateway 29s limit bypassed by separating start/status/generate
- One shared KB: simpler architecture for portfolio demo (separate KBs per tenant for production)
