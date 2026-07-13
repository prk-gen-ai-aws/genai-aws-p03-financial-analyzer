"""
Project 3 — Financial Report Analyzer
Streamlit UI v2 — all 3 templates in one click
"""

import streamlit as st
import requests
import json
import os
import time
import pandas as pd
from dotenv import load_dotenv

load_dotenv()

API_GATEWAY_URL = os.getenv('API_GATEWAY_URL')
UPLOAD_URL      = os.getenv('UPLOAD_URL')

st.set_page_config(
    page_title="Financial Report Analyzer",
    page_icon="📊",
    layout="wide"
)

# ── Session state initialization ──
if 'last_indexed_file' not in st.session_state:
    st.session_state['last_indexed_file'] = None
if 'last_indexed_size' not in st.session_state:
    st.session_state['last_indexed_size'] = None

# ── Sidebar navigation ──
st.sidebar.title("📊 Financial Analyzer")
st.sidebar.markdown("---")
page = st.sidebar.radio("Navigate", ["Analyze", "How it works", "Architecture", "About"])
st.sidebar.markdown("---")
st.sidebar.caption("Built on AWS · Powered by Amazon Bedrock")
st.sidebar.caption("RAG · Bedrock Knowledge Base · S3 Vectors")

# ============================================================
# PAGE 1: ANALYZE
# ============================================================
if page == "Analyze":
    st.title("📊 Financial Report Analyzer")
    st.subheader("AI-powered analysis of financial documents using RAG on AWS")
    st.warning("⚠️ For educational purposes only — this tool does not constitute financial or investment advice.")
    st.markdown("---")

    col1, col2 = st.columns([1, 2])

    with col1:
        st.markdown("### Upload Document")
        uploaded_file = st.file_uploader(
            "Upload a financial PDF",
            type=["pdf", "txt"],
            help="Supported: 10-K, 10-Q, earnings releases, annual reports"
        )
        st.caption("Document is indexed once — all 3 analyses run automatically.")
        analyze_button = st.button("🔍 Analyze", type="primary", disabled=not uploaded_file)

    with col2:
        if not uploaded_file:
            st.info("👈 Upload a financial document to get started.")
            st.markdown("""
            **One click gives you:**
            - 📈 Earnings Summary — key metrics and management commentary
            - ⚠️ Risk Factors — categorized risks with severity
            - 🗂️ Segment Performance — revenue breakdown by business unit

            **Supported documents:**
            - Annual reports (10-K)
            - Quarterly reports (10-Q)
            - Earnings press releases
            """)

        if uploaded_file and analyze_button:
            try:
                with st.status("Analyzing your document...", expanded=True) as status:
                    start_time = time.time()

                    # Step 1 — Get presigned URL
                    st.write("📤 Preparing secure upload...")
                    upload_response = requests.post(
                        UPLOAD_URL,
                        json={
                            'filename': uploaded_file.name,
                            'content_type': uploaded_file.type or 'application/pdf'
                        },
                        timeout=30
                    )
                    upload_data = upload_response.json()
                    presigned_url = upload_data.get('presigned_url')

                    if not presigned_url:
                        st.error("❌ Failed to get upload URL")
                        st.stop()

                    # Step 2 — Upload to S3
                    st.write("📤 Uploading document to S3...")
                    put_response = requests.put(
                        presigned_url,
                        data=uploaded_file.getvalue(),
                        headers={'Content-Type': uploaded_file.type or 'application/pdf'},
                        timeout=120
                    )
                    if put_response.status_code != 200:
                        st.error(f"❌ Upload failed: {put_response.status_code}")
                        st.stop()
                    st.write("✅ Document uploaded successfully")

                    # Step 3 — Start ingestion (skip if same file already indexed)
                    file_size = len(uploaded_file.getvalue())
                    already_indexed = (
                        st.session_state.get('last_indexed_file') == uploaded_file.name and
                        st.session_state.get('last_indexed_size') == file_size
                    )

                    if already_indexed:
                        st.write("✅ Document already indexed — skipping re-indexing")
                    else:
                        st.write("🔄 Starting document indexing...")
                        start_response = requests.post(
                            API_GATEWAY_URL,
                            json={'action': 'start'},
                            timeout=30
                        )
                        start_data = start_response.json()
                        job_id = start_data.get('job_id')

                        if not job_id:
                            st.error(f"❌ Failed to start ingestion: {start_data.get('error')}")
                            st.stop()

                        # Step 4 — Poll until complete
                        st.write("⏳ Indexing document chunks (30s for short docs, 3-5 min for full 10-K)...")
                        poll_start = time.time()

                        while True:
                            elapsed = int(time.time() - poll_start)
                            if elapsed > 300:
                                st.error("⏱️ Indexing timed out after 5 minutes")
                                st.stop()

                            status_response = requests.post(
                                API_GATEWAY_URL,
                                json={'action': 'status', 'job_id': job_id},
                                timeout=30
                            )
                            status_data = status_response.json()
                            job_status = status_data.get('status')

                            if job_status == 'COMPLETE':
                                docs_indexed = status_data.get('documents_indexed', 0)
                                st.write(f"✅ Indexing complete — {docs_indexed} document(s) indexed ({elapsed}s)")
                                # Cache successful indexing in session state
                                st.session_state['last_indexed_file'] = uploaded_file.name
                                st.session_state['last_indexed_size'] = file_size
                                break
                            elif job_status == 'FAILED':
                                st.error(f"❌ Indexing failed after {elapsed}s")
                                st.stop()
                            else:
                                st.write(f"🔄 Still indexing... ({elapsed}s elapsed)")
                                time.sleep(8)

                    # Step 5 — Generate ALL 3 templates
                    results = {}
                    templates = ['earnings_summary', 'risk_factors', 'segment_performance']
                    template_labels = {
                        'earnings_summary': '📈 Earnings Summary',
                        'risk_factors': '⚠️ Risk Factors',
                        'segment_performance': '🗂️ Segment Performance'
                    }

                    for tmpl in templates:
                        st.write(f"🧠 Running {template_labels[tmpl]} analysis...")
                        gen_response = requests.post(
                            API_GATEWAY_URL,
                            json={'action': 'generate', 'template': tmpl},
                            timeout=120
                        )
                        gen_data = gen_response.json()
                        if gen_data.get('error'):
                            st.warning(f"⚠️ {template_labels[tmpl]} failed: {gen_data['error']}")
                            results[tmpl] = None
                        else:
                            results[tmpl] = gen_data
                            st.write(f"✅ {template_labels[tmpl]} complete")

                    total_time = int(time.time() - start_time)
                    status.update(label=f"✅ Analysis complete ({total_time}s)", state="complete")

                # ── Render Results ──
                st.markdown("---")
                # Find company/period from whichever template has it
                company = 'Unknown'
                period = 'Unknown'
                for r in results.values():
                    if r and r.get('analysis'):
                        a = r['analysis']
                        if a.get('company') and a.get('company') not in ['Unknown', '']:
                            company = a['company']
                        if a.get('period') and a.get('period') not in ['Unknown', '']:
                            period = a['period']
                st.markdown(f"### Analysis Results — {uploaded_file.name}")
                st.caption(f"Company: {company} | Period: {period}")

                tab1, tab2, tab3 = st.tabs(["📈 Earnings Summary", "⚠️ Risk Factors", "🗂️ Segment Performance"])

                # ── EARNINGS SUMMARY TAB ──
                with tab1:
                    earnings = results.get('earnings_summary', {})
                    if not earnings:
                        st.warning("Earnings summary analysis not available")
                    else:
                        analysis = earnings.get('analysis', {})
                        if analysis.get('parse_error'):
                            st.write(analysis.get('raw_text', ''))
                        else:
                            metrics = analysis.get('key_metrics', [])
                            if metrics:
                                cols = st.columns(len(metrics))
                                for i, metric in enumerate(metrics):
                                    with cols[i]:
                                        delta = metric.get('change', 'N/A')
                                        delta = None if delta in ['N/A', 'Unknown', '', 'Not provided'] else delta
                                        st.metric(
                                            label=metric.get('name', ''),
                                            value=metric.get('value', 'N/A'),
                                            delta=delta
                                        )
                            st.markdown("---")
                            st.markdown("**Summary**")
                            st.write(analysis.get('summary', 'No summary available'))
                            guidance = analysis.get('guidance', '')
                            if guidance and guidance not in ['Not provided', 'Unknown', '']:
                                st.markdown(f"**Guidance:** {guidance}")
                            st.markdown("**Management Commentary**")
                            st.write(analysis.get('management_commentary', 'No commentary available'))

                            citations = earnings.get('citations', [])
                            if citations:
                                with st.expander(f"📚 Citations ({len(citations)})"):
                                    for i, c in enumerate(citations):
                                        st.markdown(f"**[{i+1}]** {c.get('text', '')[:200]}...")

                # ── RISK FACTORS TAB ──
                with tab2:
                    risks = results.get('risk_factors', {})
                    if not risks:
                        st.warning("Risk factors analysis not available")
                    else:
                        analysis = risks.get('analysis', {})
                        if analysis.get('parse_error'):
                            st.write(analysis.get('raw_text', ''))
                        else:
                            top_risk = analysis.get('top_risk', '')
                            if top_risk:
                                st.error(f"🔴 Top Risk: {top_risk}")
                            st.markdown("---")
                            risk_factors = analysis.get('risk_factors', [])
                            if risk_factors:
                                for risk in risk_factors:
                                    severity = risk.get('severity', 'Medium')
                                    icon = {'High': '🔴', 'Medium': '🟡', 'Low': '🟢'}.get(severity, '🟡')
                                    with st.expander(f"{icon} {risk.get('category', 'Risk')} — {severity}"):
                                        st.write(risk.get('description', ''))
                            st.markdown("---")
                            st.write(analysis.get('summary', ''))

                            citations = risks.get('citations', [])
                            if citations:
                                with st.expander(f"📚 Citations ({len(citations)})"):
                                    for i, c in enumerate(citations):
                                        st.markdown(f"**[{i+1}]** {c.get('text', '')[:200]}...")

                # ── SEGMENT PERFORMANCE TAB ──
                with tab3:
                    segments_result = results.get('segment_performance', {})
                    if not segments_result:
                        st.warning("Segment performance analysis not available")
                    else:
                        analysis = segments_result.get('analysis', {})
                        if analysis.get('parse_error'):
                            st.write(analysis.get('raw_text', ''))
                        else:
                            segments = analysis.get("segments", [])
                            if segments:
                                st.markdown("**Revenue by Segment**")
                                df = pd.DataFrame(segments)
                                if "name" in df.columns:
                                    st.dataframe(
                                        df.rename(columns={
                                            "name": "Segment",
                                            "revenue": "Revenue",
                                            "growth": "Growth",
                                            "margin": "Margin"
                                        }),
                                        hide_index=True,
                                        use_container_width=True
                                    )
                            else:
                                st.info("Segment data not retrieved — try re-analyzing.")
                                            'growth': 'Growth',
                                            'margin': 'Margin'
                                        }),
                                        hide_index=True,
                                        use_container_width=True
                                    )
                            st.markdown("---")
                            st.write(analysis.get('summary', ''))

                            citations = segments_result.get('citations', [])
                            if citations:
                                with st.expander(f"📚 Citations ({len(citations)})"):
                                    for i, c in enumerate(citations):
                                        st.markdown(f"**[{i+1}]** {c.get('text', '')[:200]}...")

            except requests.exceptions.Timeout:
                st.error("⏱️ Request timed out. Please try again.")
            except requests.exceptions.ConnectionError:
                st.error("🔌 Could not connect to the API.")
            except Exception as e:
                st.error(f"⚠️ Something went wrong: {str(e)}")

# ============================================================
# PAGE 2: HOW IT WORKS
# ============================================================
elif page == "How it works":
    st.title("How it works")
    st.markdown("---")
    st.markdown("""
    This tool uses **Retrieval Augmented Generation (RAG)** — a pattern that combines
    document search with AI generation to produce grounded, cited answers.
    """)

    col1, col2 = st.columns(2)
    with col1:
        st.markdown("### Step 1 — Upload")
        st.markdown("""
        Your PDF is uploaded directly to **Amazon S3** via a presigned URL.
        File bytes never pass through Lambda — S3 handles the upload directly.
        This bypasses API Gateway payload limits and handles large files efficiently.
        """)

        st.markdown("### Step 2 — Index")
        st.markdown("""
        **Amazon Bedrock Knowledge Base** reads the PDF from S3, extracts text,
        splits it into semantic chunks (~300 tokens each), generates vector embeddings
        using **Amazon Titan Embed V2**, and stores them in **Amazon S3 Vectors**.
        Indexing takes 30 seconds to 3 minutes depending on document size.
        """)

        st.markdown("### Step 3 — Retrieve")
        st.markdown("""
        Lambda sends targeted natural language questions to the Knowledge Base.
        The KB searches the vector index for semantically similar chunks and
        retrieves the most relevant passages from your document.
        """)

    with col2:
        st.markdown("### Step 4 — Generate")
        st.markdown("""
        Retrieved passages are sent to **Amazon Bedrock (Claude Haiku 4.5)**
        which generates grounded answers — it can only answer based on what was
        retrieved from your document. This reduces hallucination significantly.
        """)

        st.markdown("### Step 5 — Structure + Display")
        st.markdown("""
        A second Bedrock call formats the answers into structured JSON.
        All 3 templates (Earnings Summary, Risk Factors, Segment Performance)
        run automatically in one click — no re-upload needed.
        Results are displayed as visual dashboards with metric cards,
        risk tables, segment breakdowns, and source citations.
        """)

    st.markdown("---")
    st.markdown("### Why RAG vs direct summarization?")
    col1, col2 = st.columns(2)
    with col1:
        st.markdown("""
        **Direct summarization (P01 approach):**
        - Send first 15 pages → summarize
        - Misses 90% of a 200-page 10-K
        - Cannot answer specific questions
        - No citations
        """)
    with col2:
        st.markdown("""
        **RAG approach (this project):**
        - Full document indexed into vector store
        - Retrieves only relevant chunks per question
        - Answers specific financial questions
        - Cites source passages
        """)

    st.markdown("---")
    st.warning("⚠️ For educational purposes only — not financial or investment advice.")

# ============================================================
# PAGE 3: ARCHITECTURE
# ============================================================
elif page == "Architecture":
    st.title("Architecture")
    st.markdown("---")
    st.markdown("""
    ### Serverless RAG Pipeline on AWS

    Fully serverless architecture. Infrastructure provisioned as code
    using **CloudFormation**. Bedrock Knowledge Base and DataSource
    created via AWS CLI post-deployment.
    """)

    import os as _os
    diagram_path = _os.path.join(_os.path.dirname(__file__), '..', 'docs', 'architecture-ph1.png')
    if _os.path.exists(diagram_path):
        st.image(diagram_path)
    else:
        st.info("📐 Architecture diagram: ph1/docs/architecture-ph1.png")

    st.markdown("---")
    st.markdown("### Known Limitations (ph1)")
    st.info("""
**Financial table extraction:** Semantic chunking works well for narrative content but may miss dense numerical tables (Gross Margin, EPS, Net Income, Free Cash Flow).

**Root cause:** PDF financial tables split mid-row during chunking, losing numerical context.

**ph2 fix 1 — Smart Parsing:** Configure DataSource with parsingStrategy: BEDROCK_FOUNDATION_MODEL using Claude Sonnet to pre-process PDF tables before chunking. This extracts numerical data accurately from dense financial tables. Cost: approx USD 2-4 per 10-K ingestion. Reference: docs.aws.amazon.com/bedrock/latest/userguide/kb-chunking.html

**ph2 fix 2 — Hierarchical chunking:** Not applicable — AWS explicitly states hierarchical chunking is not recommended with S3 Vectors. Reference: docs.aws.amazon.com/bedrock/latest/userguide/kb-chunking.html
    """)
    st.markdown("---")
    st.markdown("### Component breakdown")

    components = {
        "Streamlit": "Python UI running locally. Handles file upload via presigned URL, polls ingestion status, renders visual dashboard with all 3 templates.",
        "Amazon API Gateway": "Two REST endpoints: POST /upload (presigned URL generation) and POST /analyze (ingestion + RAG generation).",
        "AWS Lambda": "Single orchestrator. Routes by path and action. Two-step RAG: natural language retrieval then JSON formatting.",
        "Amazon S3": "Document storage with presigned PUT URL for direct upload. 7-day lifecycle rule auto-deletes old documents.",
        "Amazon S3 Vectors": "Vector store for embeddings. Created with nonFilterableMetadataKeys for AMAZON_BEDROCK_TEXT to support chunks larger than 2KB.",
        "Amazon Bedrock Knowledge Base": "Manages full ingestion pipeline: PDF → text extraction → semantic chunking → Titan embedding → S3 Vectors storage.",
        "Amazon Titan Embed V2": "Embedding model. 1024 dimensions, FLOAT32. Converts text chunks into vector representations for semantic search.",
        "Amazon Bedrock Claude Haiku 4.5": "Two roles: retrieve_and_generate for natural language answers, invoke_model for structured JSON formatting.",
        "AWS SSM Parameter Store": "Stores Bedrock model ID. Swap models without changing code.",
        "IAM Roles": "Two least-privilege roles: KB service role and Lambda execution role with minimal required permissions.",
        "CloudFormation": "All infrastructure as code. KB and DataSource created via CLI due to CF schema gap for S3_VECTORS storage type."
    }

    for component, description in components.items():
        with st.expander(f"**{component}**"):
            st.markdown(description)

# ============================================================
# PAGE 4: ABOUT
# ============================================================
elif page == "About":
    st.title("About this project")
    st.markdown("---")
    st.markdown("### Gen AI on AWS — Portfolio Project")
    st.markdown("[View on GitHub](https://github.com/prk-gen-ai-aws/genai-aws-p03-financial-analyzer)")
    st.markdown("---")
    st.warning("⚠️ For educational purposes only. This tool does not constitute financial or investment advice. Always consult a qualified financial advisor before making investment decisions.")
    st.markdown("---")
    st.markdown("""
    Part of an ongoing series exploring Gen AI on AWS — applying real-world
    architecture patterns from serverless foundations to multi-agent agentic systems.

    Built with real-world practices:
    - **RAG** — Retrieval Augmented Generation for grounded, cited answers
    - **IaC** — CloudFormation for reproducible infrastructure
    - **Serverless-first** — cost-effective on a personal AWS account
    - **Least-privilege IAM** — separate roles for KB and Lambda
    - **Fork-friendly** — clone, fill one file, run one command
    """)

    st.markdown("---")
    st.markdown("### What this project demonstrates")
    col1, col2 = st.columns(2)
    with col1:
        st.markdown("""
        **Cloud Architecture:**
        - Serverless RAG pipeline on AWS
        - S3 Vectors (90% cheaper than OpenSearch Serverless)
        - Bedrock Knowledge Base with semantic chunking
        - Presigned URL pattern for direct S3 upload
        - Async ingestion with real-time polling
        """)
    with col2:
        st.markdown("""
        **Gen AI Engineering:**
        - RAG vs direct summarization tradeoffs
        - Two-step approach: retrieve then format
        - Structured output from unstructured financial text
        - Citation extraction for answer grounding
        - Domain-specific prompt templates
        """)

    st.markdown("---")
    st.markdown("### Things to consider at scale")
    st.markdown("""
    | Concern | Consideration |
    |---|---|
    | **Security** | Cognito authentication, VPC endpoints for Bedrock and S3 Vectors |
    | **Scalability** | Separate KBs per tenant, Lambda reserved concurrency |
    | **Cost** | S3 Vectors on-demand pricing, prompt caching, document TTL |
    | **Performance** | Async ingestion with SQS, streaming responses via WebSocket |
    | **Compliance** | No PII in S3, audit logging, data retention policies |
    """)
