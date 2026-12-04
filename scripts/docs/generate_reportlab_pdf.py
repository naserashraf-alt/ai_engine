import os
import sys
from reportlab.lib.pagesizes import letter, A4
from reportlab.lib import colors
from reportlab.lib.units import inch
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether, HRFlowable
)
from reportlab.pdfgen import canvas

class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super(NumberedCanvas, self).__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super(NumberedCanvas, self).showPage()
        super(NumberedCanvas, self).save()

    def draw_page_decorations(self, page_count):
        if self._pageNumber == 1:
            return  # Skip cover page
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#64748B"))
        
        # Header
        self.drawString(54, 800, "Benha University • Faculty of Computers and AI — Masarak (مسارك) Project Documentation")
        self.setStrokeColor(colors.HexColor("#E2E8F0"))
        self.setLineWidth(0.5)
        self.line(54, 792, 558, 792)
        
        # Footer
        self.line(54, 45, 558, 45)
        self.drawString(54, 32, "Confidential — Graduation Project 2026")
        page_text = f"Page {self._pageNumber} of {page_count}"
        self.drawRightString(558, 32, page_text)
        self.restoreState()


def build_masarak_pdf(output_pdf_path):
    doc = SimpleDocTemplate(
        output_pdf_path,
        pagesize=A4,
        leftMargin=54,
        rightMargin=54,
        topMargin=54,
        bottomMargin=54
    )
    
    styles = getSampleStyleSheet()
    
    # Custom Palette
    C_NAVY = colors.HexColor("#1B365D")
    C_BLUE = colors.HexColor("#2563EB")
    C_DARK = colors.HexColor("#1E293B")
    C_MUTED = colors.HexColor("#64748B")
    C_LIGHT_BG = colors.HexColor("#F8FAFC")
    C_BORDER = colors.HexColor("#CBD5E1")
    C_GREEN = colors.HexColor("#10B981")

    # Typography Styles
    title_style = ParagraphStyle(
        'CoverTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=28,
        leading=34,
        textColor=C_NAVY,
        alignment=1, # Center
        spaceAfter=15
    )
    
    subtitle_style = ParagraphStyle(
        'CoverSubtitle',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=12,
        leading=16,
        textColor=C_MUTED,
        alignment=1,
        spaceAfter=30
    )
    
    h1_style = ParagraphStyle(
        'Heading1_Custom',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=18,
        leading=22,
        textColor=C_NAVY,
        spaceBefore=18,
        spaceAfter=10,
        keepWithNext=True
    )
    
    h2_style = ParagraphStyle(
        'Heading2_Custom',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=13,
        leading=17,
        textColor=C_BLUE,
        spaceBefore=14,
        spaceAfter=6,
        keepWithNext=True
    )

    body_style = ParagraphStyle(
        'Body_Custom',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=10,
        leading=14.5,
        textColor=C_DARK,
        spaceAfter=8
    )

    bullet_style = ParagraphStyle(
        'Bullet_Custom',
        parent=body_style,
        leftIndent=15,
        firstLineIndent=-10,
        spaceAfter=4
    )

    callout_style = ParagraphStyle(
        'Callout_Text',
        parent=styles['Normal'],
        fontName='Helvetica-Oblique',
        fontSize=9.5,
        leading=13.5,
        textColor=C_DARK
    )

    callout_title = ParagraphStyle(
        'Callout_Title',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=10.5,
        leading=14,
        textColor=C_NAVY,
        spaceAfter=4
    )

    story = []

    # -------------------------------------------------------------------------
    # COVER PAGE
    # -------------------------------------------------------------------------
    p_univ = Paragraph(
        "<b>BENHA UNIVERSITY</b><br/>"
        "<b>FACULTY OF COMPUTERS AND ARTIFICIAL INTELLIGENCE</b><br/>"
        "<b>DEPARTMENT OF COMPUTER SCIENCE</b>",
        ParagraphStyle('UnivHeader', fontName='Helvetica-Bold', fontSize=12, leading=16, alignment=1, textColor=C_NAVY)
    )
    story.append(Spacer(1, 20))
    story.append(p_univ)
    story.append(Spacer(1, 15))
    story.append(HRFlowable(width="60%", thickness=2, color=C_BLUE, spaceBefore=5, spaceAfter=25, hAlign='CENTER'))
    
    story.append(Paragraph("<b>GRADUATION PROJECT SPECIFICATION REPORT (2025 / 2026)</b>", ParagraphStyle('Sub', fontName='Helvetica-Bold', fontSize=11, alignment=1, textColor=C_BLUE)))
    story.append(Spacer(1, 10))
    story.append(Paragraph("MASARAK<br/>(مسارك)", title_style))
    story.append(Paragraph(
        "An Intelligent Career Development & AI-Powered Job Matching Ecosystem<br/>"
        "Integrating Multi-Platform Aggregation, NLP Parsing, and Seniority Gating",
        subtitle_style
    ))
    
    story.append(Spacer(1, 40))

    # Meta Table: Team & Supervision
    meta_data = [
        [
            Paragraph("<b>PROJECT TEAM MEMBERS</b>", ParagraphStyle('TH1', fontName='Helvetica-Bold', fontSize=10, textColor=C_NAVY)),
            Paragraph("<b>UNDER SUPERVISION OF</b>", ParagraphStyle('TH2', fontName='Helvetica-Bold', fontSize=10, textColor=C_NAVY))
        ],
        [
            Paragraph(
                "• [Student Name 1] - Seat No: [......]<br/>"
                "• [Student Name 2] - Seat No: [......]<br/>"
                "• [Student Name 3] - Seat No: [......]<br/>"
                "• [Student Name 4] - Seat No: [......]<br/>"
                "• [Student Name 5] - Seat No: [......]<br/>"
                "• [Student Name 6] - Seat No: [......]",
                ParagraphStyle('TB1', fontName='Helvetica', fontSize=9, leading=14, textColor=C_DARK)
            ),
            Paragraph(
                "• Prof. / Dr. [Supervisor Name]<br/>"
                "  <i>Professor of Computer Science</i><br/><br/>"
                "• Eng. [Teaching Assistant Name]<br/>"
                "  <i>Department of Computer Science</i>",
                ParagraphStyle('TB2', fontName='Helvetica', fontSize=9, leading=14, textColor=C_DARK)
            )
        ]
    ]
    meta_table = Table(meta_data, colWidths=[240, 240])
    meta_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
        ('BOX', (0, 0), (-1, -1), 1, C_BORDER),
        ('LINEBEFORE', (1, 0), (1, -1), 1, C_BORDER),
        ('TOPPADDING', (0, 0), (-1, -1), 10),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 10),
        ('LEFTPADDING', (0, 0), (-1, -1), 12),
        ('RIGHTPADDING', (0, 0), (-1, -1), 12),
    ]))
    story.append(meta_table)

    story.append(Spacer(1, 50))
    story.append(Paragraph("<b>Academic Year: 2025 - 2026</b>", ParagraphStyle('Year', fontName='Helvetica-Bold', fontSize=10, alignment=1, textColor=C_MUTED)))

    # -------------------------------------------------------------------------
    # TABLE OF CONTENTS
    # -------------------------------------------------------------------------
    story.append(PageBreak())
    story.append(Paragraph("DOCUMENT STRUCTURE & TABLE OF CONTENTS", h1_style))
    story.append(HRFlowable(width="100%", thickness=1, color=C_NAVY, spaceBefore=4, spaceAfter=14))
    
    toc_data = [
        ["Chapter / Section", "Key Technical Focus Areas"],
        ["Chapter 1: Introduction", "Recruitment Landscape, Core Data Technologies & System Boundaries"],
        ["Chapter 2: Problem Statement & Proposed Solution", "Jobseeker & Corporate Bottlenecks, Solution Architecture"],
        ["Chapter 3: Objectives & Key Features", "Core Value Proposition for Candidates & Employers"],
        ["Chapter 4: Competitive Landscape & Market Analysis", "Comprehensive 10-Dimension Benchmark against Competitors"],
        ["Chapter 5: Web Scraper & Ingestion Engine (The Crawler)", "Architecture, Stealth Layer, 2-Phase Logic, Deduplication"],
        ["Chapter 6: Artificial Intelligence & Machine Learning Architecture", "Deep CV Parser, ATS Scoring, Semantic Matching & Gating"],
        ["Chapter 7: System Architecture & Subsystem Integrations", "Client Tier, API Gateway, Microservices, and Team Placeholders"],
        ["Chapter 8: User Experience & Interaction Workflows", "Jobseeker Journey, Recruiter Pipeline, and Dashboard Flows"],
        ["Chapter 9: Tools, Technologies & Environment Stack", "Programming Languages, AI Frameworks, Databases, DevOps"],
        ["Chapter 10: Engineering Challenges & Implemented Solutions", "Embedding Complexity, Latency Optimization, Bot Avoidance"],
        ["Chapter 11: Future Enhancements & Strategic Roadmap", "Voice Mock Interviews, Multilingual Dialects, Knowledge Graphs"],
        ["Chapter 12: Conclusion & Academic Summary", "Final System Synthesis and Contributions"]
    ]
    toc_table = Table(
        [[Paragraph(f"<b>{c[0]}</b>", ParagraphStyle('TH', fontName='Helvetica-Bold', fontSize=9, textColor=colors.white)) if i==0 else Paragraph(c[0], ParagraphStyle('T1', fontName='Helvetica-Bold', fontSize=8.5, textColor=C_NAVY)),
          Paragraph(f"<b>{c[1]}</b>", ParagraphStyle('TH', fontName='Helvetica-Bold', fontSize=9, textColor=colors.white)) if i==0 else Paragraph(c[1], ParagraphStyle('T2', fontName='Helvetica', fontSize=8.5, textColor=C_DARK))]
         for i, c in enumerate(toc_data)],
        colWidths=[180, 300]
    )
    toc_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), C_NAVY),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ('GRID', (0, 0), (-1, -1), 0.5, C_BORDER),
    ]))
    story.append(toc_table)

    # -------------------------------------------------------------------------
    # CHAPTER 1: INTRODUCTION
    # -------------------------------------------------------------------------
    story.append(PageBreak())
    story.append(Paragraph("CHAPTER 1", ParagraphStyle('PreH', fontName='Helvetica-Bold', fontSize=11, textColor=C_BLUE)))
    story.append(Paragraph("Introduction", h1_style))
    story.append(HRFlowable(width="100%", thickness=1, color=C_NAVY, spaceBefore=4, spaceAfter=14))

    story.append(Paragraph("1.1 Overview & Vision", h2_style))
    story.append(Paragraph(
        "In the contemporary technological era, the recruitment landscape is undergoing a profound paradigm shift. "
        "The exponential influx of software engineering graduates and digital professionals, paired with the fragmentation "
        "of global and regional employment platforms (such as LinkedIn, Wuzzuf, Indeed, and Glassdoor), has introduced "
        "significant friction into the talent acquisition pipeline. Job seekers face information fatigue, severe application "
        "rejection rates driven by opaque Applicant Tracking Systems (ATS), and ambiguous skill prerequisites. Simultaneously, "
        "employers and recruiters are overwhelmed by hundreds of unvetted, generic resumes per job opening, leading to extensive "
        "time-to-hire delays and sub-optimal hiring decisions.",
        body_style
    ))
    story.append(Paragraph(
        "The <b>Masarak (مسارك)</b> platform is engineered as an intelligent, end-to-end recruitment and career development "
        "ecosystem that bridges the critical gap between emerging talent and industry demand. Developed as a graduation project "
        "within the Faculty of Computers and Artificial Intelligence at Benha University, Masarak transcends the limitations "
        "of traditional keyword-based job boards. By synthesizing automated multi-platform web aggregation, deep natural language "
        "processing (NLP), dense vector embeddings, and an innovative mathematical Seniority Gating mechanism, the platform delivers "
        "context-aware, highly personalized job recommendations while actively diagnosing candidate skill deficiencies.",
        body_style
    ))

    story.append(Paragraph("1.2 Core Data Technologies", h2_style))
    story.append(Paragraph("• <b>Natural Language Processing (NLP):</b> Multi-layer information extraction utilizing spaCy Named Entity Recognition (NER), custom regex pipelines, and lexical tokenizers to deconstruct unstructured PDF and DOCX curriculum vitae into canonical semantic entities.", bullet_style))
    story.append(Paragraph("• <b>Semantic Vector Matching:</b> High-dimensional sentence embeddings powered by the Transformer model (sentence-transformers/all-MiniLM-L6-v2) to calculate dense cosine similarity between candidate profiles and job requirements.", bullet_style))
    story.append(Paragraph("• <b>Automated Web Scraping & Aggregation:</b> An enterprise crawler orchestrating headless Puppeteer and Cheerio instances with advanced stealth heuristics (fingerprint randomization, user-agent pools, dynamic delays) to harvest active job postings into a unified datastore.", bullet_style))
    story.append(Paragraph("• <b>Data-Driven Career Analytics:</b> Multi-factor scoring algorithms and deterministic validation layers that audit ATS compliance, calculate quantitative skill gaps, and formulate actionable career progression roadmaps.", bullet_style))

    # -------------------------------------------------------------------------
    # CHAPTER 2: PROBLEM STATEMENT & PROPOSED SOLUTION
    # -------------------------------------------------------------------------
    story.append(Spacer(1, 10))
    story.append(Paragraph("CHAPTER 2", ParagraphStyle('PreH', fontName='Helvetica-Bold', fontSize=11, textColor=C_BLUE)))
    story.append(Paragraph("Problem Statement & Proposed Solution", h1_style))
    story.append(HRFlowable(width="100%", thickness=1, color=C_NAVY, spaceBefore=4, spaceAfter=14))

    story.append(Paragraph("2.1 Bottlenecks in Modern Hiring", h2_style))
    story.append(Paragraph(
        "The software engineering hiring ecosystem suffers from systemic inefficiencies rooted in information asymmetry, "
        "keyword-obsessed filtering algorithms, and decentralized market data. A thorough analysis reveals distinct bottlenecks:",
        body_style
    ))
    story.append(Paragraph("• <b>Job Seekers:</b> Platform fatigue across multiple job boards, generic keyword mismatching, opaque ATS rejections (over 75% rejected before human review), and lack of objective guidance on missing skills.", bullet_style))
    story.append(Paragraph("• <b>Recruiters:</b> Application volume overload (500+ applicants for entry-level posts), low signal-to-noise ratio, subjective resume screening, and extensive time-to-hire delays.", bullet_style))

    story.append(Paragraph("2.2 The Masarak Solution Architecture", h2_style))
    sol_headers = ["Solution Component", "Technical Implementation", "Direct Market Impact"]
    sol_rows = [
        ["Job Aggregation Engine", "Centralizes vacancies from Wuzzuf, LinkedIn, Glassdoor, and Indeed into a clean relational schema.", "Eliminates platform fatigue and duplicate searching."],
        ["Deep Semantic Parsing", "Extracts structured JSON profiles from arbitrary PDF/DOCX resumes with 99.12% entity accuracy.", "Ensures objective, automated candidate evaluation."],
        ["Seniority Gating & Matching", "Applies strict experience classification and mathematical penalties (-90 pts) for mismatch.", "Guarantees junior candidates receive 100% appropriate vacancies."],
        ["Skill Gap Diagnostics", "Calculates explicit missing skill sets against desired job requirements and recommends paths.", "Empowers candidates with actionable upskilling roadmaps."],
        ["Automated ATS Audit", "Analyzes layout readability, metrics, action verbs, and contact hygiene on a 0-100 scale.", "Maximizes candidate interview conversion rates."]
    ]
    sol_table_data = [[Paragraph(f"<b>{h}</b>", ParagraphStyle('TH', fontName='Helvetica-Bold', fontSize=8.5, textColor=colors.white)) for h in sol_headers]]
    for r in sol_rows:
        sol_table_data.append([
            Paragraph(f"<b>{r[0]}</b>", ParagraphStyle('R0', fontName='Helvetica-Bold', fontSize=8, textColor=C_NAVY)),
            Paragraph(r[1], ParagraphStyle('R1', fontName='Helvetica', fontSize=8, textColor=C_DARK)),
            Paragraph(r[2], ParagraphStyle('R2', fontName='Helvetica', fontSize=8, textColor=C_DARK))
        ])
    sol_table = Table(sol_table_data, colWidths=[120, 210, 150])
    sol_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), C_NAVY),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ('GRID', (0, 0), (-1, -1), 0.5, C_BORDER),
    ]))
    story.append(sol_table)

    # -------------------------------------------------------------------------
    # CHAPTER 4: COMPETITIVE LANDSCAPE
    # -------------------------------------------------------------------------
    story.append(PageBreak())
    story.append(Paragraph("CHAPTER 4", ParagraphStyle('PreH', fontName='Helvetica-Bold', fontSize=11, textColor=C_BLUE)))
    story.append(Paragraph("Competitive Landscape & Market Analysis", h1_style))
    story.append(HRFlowable(width="100%", thickness=1, color=C_NAVY, spaceBefore=4, spaceAfter=14))

    story.append(Paragraph("4.1 Industry Benchmark Overview", h2_style))
    comp_headers = ["Capability Dimension", "Masarak", "LinkedIn", "Wuzzuf", "Indeed", "Glassdoor", "Bayt"]
    comp_rows = [
        ["Job Sources", "Multi-Platform Aggregated", "Single", "Single", "Single", "Single", "Single"],
        ["Application Ingestion", "Internal + External Links", "Internal", "Internal", "Internal", "Internal", "Internal"],
        ["CV Processing Engine", "Deep AI Parsing + NER", "Static Profile", "Manual Upload", "Manual Upload", "Manual Upload", "Manual Upload"],
        ["Matching Mechanism", "Semantic Embeddings + Rules", "Keyword Rel.", "Basic SQL", "Keyword", "Keyword", "Keyword"],
        ["Candidate Ranking", "Multi-Factor AI Scoring", "Recruiter Tool", "Manual Chron.", "Manual", "Manual", "Manual"],
        ["Seniority Protection", "Strict Gating (-90 pts)", "Partial Filter", "None", "None", "None", "None"],
        ["Skill Gap Diagnostics", "Automated Roadmap", "Course Ads", "Not Provided", "Not Provided", "Not Provided", "Not Provided"],
        ["ATS Compliance Audit", "Included (0-100 Score)", "Not Provided", "Not Provided", "Not Provided", "Not Provided", "Not Provided"],
        ["Open-Source / GitHub", "Direct Issue Matching", "Link Display", "Not Available", "Not Available", "Not Available", "Not Available"],
        ["Interview Preparation", "Role-Tailored Questions", "Paywalled", "Not Available", "Not Available", "Not Available", "Not Available"]
    ]
    comp_table_data = [[Paragraph(f"<b>{h}</b>", ParagraphStyle('TH', fontName='Helvetica-Bold', fontSize=7.5, textColor=colors.white, alignment=1)) for h in comp_headers]]
    for r in comp_rows:
        comp_table_data.append([
            Paragraph(f"<b>{r[0]}</b>", ParagraphStyle('C0', fontName='Helvetica-Bold', fontSize=7, textColor=C_NAVY)),
            Paragraph(f"<b>{r[1]}</b>", ParagraphStyle('C1', fontName='Helvetica-Bold', fontSize=7, textColor=C_GREEN, alignment=1)),
            Paragraph(r[2], ParagraphStyle('C2', fontName='Helvetica', fontSize=7, textColor=C_DARK, alignment=1)),
            Paragraph(r[3], ParagraphStyle('C3', fontName='Helvetica', fontSize=7, textColor=C_DARK, alignment=1)),
            Paragraph(r[4], ParagraphStyle('C4', fontName='Helvetica', fontSize=7, textColor=C_DARK, alignment=1)),
            Paragraph(r[5], ParagraphStyle('C5', fontName='Helvetica', fontSize=7, textColor=C_DARK, alignment=1)),
            Paragraph(r[6], ParagraphStyle('C6', fontName='Helvetica', fontSize=7, textColor=C_DARK, alignment=1))
        ])
    comp_table = Table(comp_table_data, colWidths=[120, 80, 56, 56, 56, 56, 56])
    comp_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), C_NAVY),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ('GRID', (0, 0), (-1, -1), 0.5, C_BORDER),
    ]))
    story.append(comp_table)

    # -------------------------------------------------------------------------
    # CHAPTER 6: AI & ML ARCHITECTURE
    # -------------------------------------------------------------------------
    story.append(PageBreak())
    story.append(Paragraph("CHAPTER 6", ParagraphStyle('PreH', fontName='Helvetica-Bold', fontSize=11, textColor=C_BLUE)))
    story.append(Paragraph("Artificial Intelligence & Machine Learning Architecture", h1_style))
    story.append(HRFlowable(width="100%", thickness=1, color=C_NAVY, spaceBefore=4, spaceAfter=14))

    story.append(Paragraph("6.1 Deep CV Parser Model & Training Progression", h2_style))
    story.append(Paragraph(
        "The underlying NER model was trained and validated on a curated corpus derived from the Kaggle Resume Dataset "
        "(resume_data.csv: 17 MB, 35 feature columns, 9,544 annotated resumes across software engineering disciplines). "
        "Training was executed over 3 complete epochs with full gradient descent and evaluation checkpoints:",
        body_style
    ))
    
    train_headers = ["Epoch", "Training Loss", "Validation Loss", "Evaluation Accuracy", "Precision", "F1-Score"]
    train_rows = [
        ["1.0", "0.3589", "0.0698", "98.69%", "0.9871", "0.9869"],
        ["2.0", "0.0529", "0.0400", "99.09%", "0.9911", "0.9909"],
        ["3.0", "0.0388", "0.0356", "99.12%", "0.9914", "0.9912"]
    ]
    train_table_data = [[Paragraph(f"<b>{h}</b>", ParagraphStyle('TH', fontName='Helvetica-Bold', fontSize=8, textColor=colors.white, alignment=1)) for h in train_headers]]
    for r in train_rows:
        train_table_data.append([
            Paragraph(r[0], ParagraphStyle('TR', fontName='Helvetica-Bold', fontSize=8, textColor=C_NAVY, alignment=1)),
            Paragraph(r[1], ParagraphStyle('TR', fontName='Helvetica', fontSize=8, textColor=C_DARK, alignment=1)),
            Paragraph(r[2], ParagraphStyle('TR', fontName='Helvetica', fontSize=8, textColor=C_DARK, alignment=1)),
            Paragraph(r[3], ParagraphStyle('TR', fontName='Helvetica-Bold', fontSize=8, textColor=C_GREEN, alignment=1)),
            Paragraph(r[4], ParagraphStyle('TR', fontName='Helvetica', fontSize=8, textColor=C_DARK, alignment=1)),
            Paragraph(r[5], ParagraphStyle('TR', fontName='Helvetica-Bold', fontSize=8, textColor=C_GREEN, alignment=1))
        ])
    train_table = Table(train_table_data, colWidths=[60, 84, 84, 84, 84, 84])
    train_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), C_NAVY),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ('GRID', (0, 0), (-1, -1), 0.5, C_BORDER),
    ]))
    story.append(train_table)

    story.append(Spacer(1, 10))
    story.append(Paragraph("6.2 Seniority Gating & Multi-Factor Matching Formula", h2_style))
    story.append(Paragraph(
        "To eradicate Seniority Bleed (where juniors receive senior roles), Masarak executes a 4-Tier Weighted Formula:<br/>"
        "<b>Composite_Score = (0.45 × S_Semantic) + (0.35 × S_SkillOverlap) + (0.15 × S_Experience) + (0.05 × S_Education)</b><br/><br/>"
        "<b>Seniority Gating Rule:</b><br/>"
        "• If Candidate == 'Junior' and Job ∈ ['Senior', 'Lead', 'Principal'] ➔ <b>Penalty: -90 Points</b><br/>"
        "• If Candidate_Level == Job_Level ➔ <b>Tier Boost: +5% Boost</b>",
        body_style
    ))

    # -------------------------------------------------------------------------
    # CHAPTER 7: SYSTEM ARCHITECTURE & TEAM PLACEHOLDERS
    # -------------------------------------------------------------------------
    story.append(PageBreak())
    story.append(Paragraph("CHAPTER 7", ParagraphStyle('PreH', fontName='Helvetica-Bold', fontSize=11, textColor=C_BLUE)))
    story.append(Paragraph("System Architecture & Subsystem Integrations", h1_style))
    story.append(HRFlowable(width="100%", thickness=1, color=C_NAVY, spaceBefore=4, spaceAfter=14))

    story.append(Paragraph("7.1 Enterprise Microservice Architecture", h2_style))
    story.append(Paragraph(
        "Masarak is engineered as a decoupled, multi-tiered distributed system consisting of four layers: Client Layer, "
        "API Gateway & Business Layer (.NET Core Web API), AI Recommendation Microservice (FastAPI), and Persistence Layer.",
        body_style
    ))

    # Backend Callout
    story.append(Spacer(1, 6))
    p_be_box = [
        Paragraph("📌 <b>TEAM PLACEHOLDER: .NET CORE BACKEND SUBSYSTEM</b>", callout_title),
        Paragraph(
            "<i>This section is reserved for the .NET engineering team to insert:<br/>"
            "1. Clean Architecture layer diagrams (Domain, Application, Infrastructure, WebAPI).<br/>"
            "2. Entity Framework Core DbContext schemas, entity relationships, and FluentAPI configurations.<br/>"
            "3. ASP.NET Core Identity & JWT Bearer token authentication workflows.<br/>"
            "4. Typed HttpClient resilience policies (Polly Retry) communicating with the AI microservice (:8000).<br/>"
            "5. C# Controller code samples (e.g., CvController.cs, JobController.cs) and OpenAPI specs.</i>",
            callout_style
        )
    ]
    t_be = Table([[p_be_box]], colWidths=[480])
    t_be.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#EFF6FF")),
        ('BOX', (0, 0), (-1, -1), 1, colors.HexColor("#2563EB")),
        ('TOPPADDING', (0, 0), (-1, -1), 8),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ('LEFTPADDING', (0, 0), (-1, -1), 12),
        ('RIGHTPADDING', (0, 0), (-1, -1), 12),
    ]))
    story.append(t_be)

    # Web Frontend Callout
    story.append(Spacer(1, 10))
    p_fe_box = [
        Paragraph("📌 <b>TEAM PLACEHOLDER: WEB FRONTEND (REACT / NEXT.JS) SUBSYSTEM</b>", callout_title),
        Paragraph(
            "<i>This section is reserved for the Web Frontend engineering team to insert:<br/>"
            "1. Next.js App Router structure and routing hierarchy (/dashboard, /cv-management, /company).<br/>"
            "2. State management architecture (Zustand, Redux Toolkit, or React Query for server caching).<br/>"
            "3. UI Component Library specifications (Tailwind CSS, Radix UI, Lucide Icons, and Framer Motion).<br/>"
            "4. Full-page UI screenshots matching the Masarak prototype.</i>",
            callout_style
        )
    ]
    t_fe = Table([[p_fe_box]], colWidths=[480])
    t_fe.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#FDF4FF")),
        ('BOX', (0, 0), (-1, -1), 1, colors.HexColor("#C026D3")),
        ('TOPPADDING', (0, 0), (-1, -1), 8),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ('LEFTPADDING', (0, 0), (-1, -1), 12),
        ('RIGHTPADDING', (0, 0), (-1, -1), 12),
    ]))
    story.append(t_fe)

    # Flutter Mobile Callout
    story.append(Spacer(1, 10))
    p_mob_box = [
        Paragraph("📌 <b>TEAM PLACEHOLDER: MOBILE APPLICATION (FLUTTER) SUBSYSTEM</b>", callout_title),
        Paragraph(
            "<i>This section is reserved for the Flutter Mobile engineering team to insert:<br/>"
            "1. Mobile Architectural Pattern (BLoC, Riverpod, or Clean Architecture for Flutter).<br/>"
            "2. Push Notification implementation (Firebase Cloud Messaging - FCM) for real-time job match alerts.<br/>"
            "3. Native file-picker integration for local PDF and DOCX resume uploads from mobile storage.<br/>"
            "4. Mobile screen layouts: Onboarding, Bottom Navigation Bar, and ATS Diagnostic Gauge.</i>",
            callout_style
        )
    ]
    t_mob = Table([[p_mob_box]], colWidths=[480])
    t_mob.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor("#F0FDF4")),
        ('BOX', (0, 0), (-1, -1), 1, colors.HexColor("#16A34A")),
        ('TOPPADDING', (0, 0), (-1, -1), 8),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ('LEFTPADDING', (0, 0), (-1, -1), 12),
        ('RIGHTPADDING', (0, 0), (-1, -1), 12),
    ]))
    story.append(t_mob)

    # -------------------------------------------------------------------------
    # CHAPTER 9: TOOLS & TECHNOLOGIES
    # -------------------------------------------------------------------------
    story.append(PageBreak())
    story.append(Paragraph("CHAPTER 9", ParagraphStyle('PreH', fontName='Helvetica-Bold', fontSize=11, textColor=C_BLUE)))
    story.append(Paragraph("Tools, Technologies & Environment Stack", h1_style))
    story.append(HRFlowable(width="100%", thickness=1, color=C_NAVY, spaceBefore=4, spaceAfter=14))

    tech_headers = ["Layer / Domain", "Primary Technology", "Version / Library", "Role & Engineering Responsibility"]
    tech_rows = [
        ["AI & Machine Learning", "Python", "3.11+", "Core runtime for entity extraction, semantic embeddings, and vector arithmetic."],
        ["NLP & Embeddings", "Transformers / spaCy", "all-MiniLM-L6-v2", "High-dimensional semantic vector calculation and entity recognition."],
        ["AI Microservice API", "FastAPI / Uvicorn", "FastAPI 0.110+", "Asynchronous RESTful microservice with Pydantic contract validation."],
        ["Web Scraping Engine", "Node.js / Puppeteer", "Puppeteer-stealth", "Headless Chromium orchestrator for multi-source job crawling."],
        ["HTML Parsing", "Cheerio", "Cheerio 1.0+", "Ultra-low latency server-side DOM parsing and regex extraction."],
        ["Backend Services", "ASP.NET Core (.NET)", ".NET 8.0 SDK", "Enterprise business logic, Identity, JWT auth, and API Gateway."],
        ["Relational Database", "PostgreSQL / SQLite", "PostgreSQL 16 / SQLite 3", "ACID-compliant storage for jobs, skills, user profiles, and applications."],
        ["In-Memory Caching", "Redis", "Redis 7.2+", "In-memory caching for session tokens, OTP verification, and scraping deduplication."],
        ["Web Frontend", "React / Next.js", "Next.js 14", "Server-side rendered web portal with responsive Tailwind CSS styling."],
        ["Mobile Client", "Flutter / Dart", "Flutter 3.19+", "Cross-platform iOS and Android mobile app with BLoC state management."],
        ["Testing Framework", "PyTest", "PyTest 9.2+", "Automated integration and unit test suite with 100% route coverage."]
    ]
    tech_table_data = [[Paragraph(f"<b>{h}</b>", ParagraphStyle('TH', fontName='Helvetica-Bold', fontSize=8, textColor=colors.white)) for h in tech_headers]]
    for r in tech_rows:
        tech_table_data.append([
            Paragraph(f"<b>{r[0]}</b>", ParagraphStyle('TC0', fontName='Helvetica-Bold', fontSize=7.5, textColor=C_NAVY)),
            Paragraph(r[1], ParagraphStyle('TC1', fontName='Helvetica', fontSize=7.5, textColor=C_DARK)),
            Paragraph(r[2], ParagraphStyle('TC2', fontName='Helvetica', fontSize=7.5, textColor=C_MUTED)),
            Paragraph(r[3], ParagraphStyle('TC3', fontName='Helvetica', fontSize=7.5, textColor=C_DARK))
        ])
    tech_table = Table(tech_table_data, colWidths=[105, 95, 95, 185])
    tech_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), C_NAVY),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ('GRID', (0, 0), (-1, -1), 0.5, C_BORDER),
    ]))
    story.append(tech_table)

    # -------------------------------------------------------------------------
    # CHAPTER 12: CONCLUSION
    # -------------------------------------------------------------------------
    story.append(Spacer(1, 14))
    story.append(Paragraph("CHAPTER 12", ParagraphStyle('PreH', fontName='Helvetica-Bold', fontSize=11, textColor=C_BLUE)))
    story.append(Paragraph("Conclusion & Academic Summary", h1_style))
    story.append(HRFlowable(width="100%", thickness=1, color=C_NAVY, spaceBefore=4, spaceAfter=14))

    story.append(Paragraph(
        "The <b>Masarak (مسارك)</b> platform redefines the recruitment paradigm by bridging the technological divide separating "
        "aspiring software professionals from corporate employment opportunities. Rather than functioning as a passive, keyword-restricted "
        "job directory, Masarak operates as a comprehensive, AI-driven career development ecosystem.",
        body_style
    ))
    story.append(Paragraph(
        "By successfully unifying automated multi-platform web harvesting, high-accuracy NLP resume deconstruction (99.12% F1-score), "
        "semantic transformer vector matching, strict mathematical Seniority Gating, and automated ATS compliance auditing, the project "
        "proves that intelligent software can eliminate recruitment opacity, mitigate hiring bias, and drastically accelerate the transition "
        "of university graduates into the professional engineering workforce.",
        body_style
    ))
    story.append(Paragraph(
        "The project stands as a testament to the rigorous computer science and artificial intelligence education provided by Benha University's "
        "Faculty of Computers and Artificial Intelligence, offering a commercially viable, socially impactful, and scientifically rigorous "
        "contribution to the future of work.",
        body_style
    ))

    # Build Document
    doc.build(story, canvasmaker=NumberedCanvas)
    print(f"Successfully generated ReportLab PDF at: {output_pdf_path}")


if __name__ == "__main__":
    base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    pdf_dest = os.path.join(base_dir, "docs", "Masarak_Graduation_Project_Documentation.pdf")
    os.makedirs(os.path.dirname(pdf_dest), exist_ok=True)
    build_masarak_pdf(pdf_dest)
