"""
=============================================================================
src/cv_builder.py - ATS-Compliant Resume Regenerator (PDF & DOCX)
=============================================================================

Purpose:
- Transforms an extracted ResumeProfile + Google XYZ ATS optimizations into a
  clean, single-column, enterprise ATS-friendly resume ready for immediate download
  in PDF, Microsoft Word (.docx), or Markdown format.
=============================================================================
"""

import io
from typing import Optional, List
import docx
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, HRFlowable

from src.schemas import ResumeProfile
from src.agent_advisor import ATSSpecialistAgent
from src.ats_scorer import ATSCompatibilityScorer


class ATSCVBuilder:
    """Builds clean single-column ATS-optimized resumes from ResumeProfile."""

    @classmethod
    def _prepare_optimized_content(
        cls,
        profile: ResumeProfile,
        target_job_description: Optional[str] = None
    ) -> dict:
        makeovers = ATSSpecialistAgent.generate_makeovers(profile, [])
        ats_eval = ATSCompatibilityScorer.evaluate(profile, target_job_description=target_job_description)

        skills = list(profile.normalized_skills_flat)
        if ats_eval.targeted_job_match and ats_eval.targeted_job_match.matched_keywords:
            # Prioritize job-matched keywords first in skills section
            matched_set = set(ats_eval.targeted_job_match.matched_keywords)
            skills = [s for s in skills if s in matched_set] + [s for s in skills if s not in matched_set]

        return {
            "profile": profile,
            "makeovers": makeovers,
            "ats_score": ats_eval.overall_score,
            "prioritized_skills": skills
        }

    @classmethod
    def build_docx(cls, profile: ResumeProfile, target_job_description: Optional[str] = None) -> bytes:
        ctx = cls._prepare_optimized_content(profile, target_job_description)
        doc = docx.Document()
        for sec in doc.sections:
            sec.top_margin = Inches(0.6)
            sec.bottom_margin = Inches(0.6)
            sec.left_margin = Inches(0.65)
            sec.right_margin = Inches(0.65)

        p_info = profile.personal_info
        h_p = doc.add_paragraph()
        h_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_name = h_p.add_run(f"{p_info.full_name or 'Candidate'}\n")
        r_name.font.size = Pt(18)
        r_name.font.bold = True
        r_name.font.color.rgb = RGBColor(27, 54, 93)

        headline_text = p_info.headline or f"{profile.seniority_level} {profile.primary_domain}"
        r_hl = h_p.add_run(f"{headline_text}\n")
        r_hl.font.size = Pt(11)
        r_hl.font.bold = True
        r_hl.font.color.rgb = RGBColor(37, 99, 235)

        contact_parts = [x for x in [
            p_info.location,
            p_info.phone,
            p_info.email,
            (p_info.links or {}).get("linkedin"),
            (p_info.links or {}).get("github")
        ] if x]
        r_c = h_p.add_run(" | ".join(contact_parts))
        r_c.font.size = Pt(9.5)
        r_c.font.color.rgb = RGBColor(71, 85, 105)

        def add_sec_title(title: str):
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(8)
            p.paragraph_format.space_after = Pt(2)
            r = p.add_run(title.upper())
            r.font.bold = True
            r.font.size = Pt(11.5)
            r.font.color.rgb = RGBColor(27, 54, 93)

        # Summary
        add_sec_title("Professional Summary")
        p_sum = doc.add_paragraph(profile.professional_summary or f"{headline_text} skilled in {', '.join(ctx['prioritized_skills'][:6])}.")
        p_sum.paragraph_format.space_after = Pt(4)

        # Skills
        if ctx["prioritized_skills"]:
            add_sec_title("Technical Skills")
            doc.add_paragraph(", ".join(s.upper() if s in ("sql", "etl", "elt", "aws", "gcp", "qa") else s.title() for s in ctx["prioritized_skills"][:22]))

        # Work Experience
        if profile.work_experience:
            add_sec_title("Experience")
            for exp in profile.work_experience:
                ep = doc.add_paragraph()
                ep.paragraph_format.space_after = Pt(2)
                r1 = ep.add_run(f"{exp.job_title} — {exp.company}")
                r1.font.bold = True
                date_str = f" ({exp.start_date or ''}{' - ' + exp.end_date if exp.end_date else ''})" if (exp.start_date or exp.end_date) else ""
                if date_str.strip() != "()":
                    ep.add_run(date_str)
                bullets = exp.key_achievements or ([exp.description] if exp.description else [])
                for b in bullets[:4]:
                    bp = doc.add_paragraph(f"• {b}")
                    bp.paragraph_format.left_indent = Inches(0.2)
                    bp.paragraph_format.space_after = Pt(1)

        # Projects (with XYZ optimized bullets applied!)
        if profile.projects:
            add_sec_title("Key Technical Projects")
            makeover_map = {m.section.replace("Technical Projects / ", ""): m.after_bullet for m in ctx["makeovers"]}
            for proj in profile.projects:
                pp = doc.add_paragraph()
                pp.paragraph_format.space_after = Pt(2)
                pr = pp.add_run(proj.title)
                pr.font.bold = True
                if proj.technologies:
                    pp.add_run(f"  [{', '.join(proj.technologies[:5])}]")
                bullet_text = makeover_map.get(proj.title, proj.description)
                if bullet_text:
                    bp = doc.add_paragraph(f"• {bullet_text}")
                    bp.paragraph_format.left_indent = Inches(0.2)
                    bp.paragraph_format.space_after = Pt(2)

        # Education
        if profile.education:
            add_sec_title("Education")
            for edu in profile.education:
                ep = doc.add_paragraph()
                r1 = ep.add_run(f"{edu.degree} in {edu.field_of_study or 'Computer Science'} — {edu.institution}")
                r1.font.bold = True
                extras = [x for x in [edu.graduation_year, f"GPA: {edu.grade_or_gpa}" if edu.grade_or_gpa else None] if x]
                if extras:
                    ep.add_run(f" ({' | '.join(extras)})")

        buf = io.BytesIO()
        doc.save(buf)
        buf.seek(0)
        return buf.getvalue()

    @classmethod
    def build_pdf(cls, profile: ResumeProfile, target_job_description: Optional[str] = None) -> bytes:
        ctx = cls._prepare_optimized_content(profile, target_job_description)
        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=42, rightMargin=42, topMargin=38, bottomMargin=38)
        styles = getSampleStyleSheet()

        navy = colors.HexColor("#1B365D")
        blue = colors.HexColor("#2563EB")
        dark = colors.HexColor("#1E293B")
        muted = colors.HexColor("#475569")

        s_name = ParagraphStyle("CVName", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=17, leading=21, textColor=navy, alignment=1)
        s_hl = ParagraphStyle("CVHeadline", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=blue, alignment=1)
        s_contact = ParagraphStyle("CVContact", parent=styles["Normal"], fontName="Helvetica", fontSize=8.5, leading=12, textColor=muted, alignment=1, spaceAfter=8)
        s_sec = ParagraphStyle("CVSec", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=navy, spaceBefore=8, spaceAfter=3)
        s_body = ParagraphStyle("CVBody", parent=styles["Normal"], fontName="Helvetica", fontSize=9.2, leading=13, textColor=dark, spaceAfter=3)
        s_bullet = ParagraphStyle("CVBullet", parent=s_body, leftIndent=12, firstLineIndent=-8, spaceAfter=2)

        p_info = profile.personal_info
        headline_text = p_info.headline or f"{profile.seniority_level} {profile.primary_domain}"
        contact_parts = [x for x in [
            p_info.location, p_info.phone, p_info.email,
            (p_info.links or {}).get("linkedin"), (p_info.links or {}).get("github")
        ] if x]

        story = [
            Paragraph(p_info.full_name or "Candidate", s_name),
            Paragraph(headline_text, s_hl),
            Paragraph(" | ".join(contact_parts), s_contact),
            HRFlowable(width="100%", thickness=1, color=navy, spaceAfter=6),
            Paragraph("PROFESSIONAL SUMMARY", s_sec),
            Paragraph(profile.professional_summary or f"{headline_text} skilled in {', '.join(ctx['prioritized_skills'][:6])}.", s_body)
        ]

        if ctx["prioritized_skills"]:
            story.append(Paragraph("TECHNICAL SKILLS", s_sec))
            story.append(Paragraph(", ".join(ctx["prioritized_skills"][:24]), s_body))

        if profile.work_experience:
            story.append(Paragraph("EXPERIENCE", s_sec))
            for exp in profile.work_experience:
                date_str = f" ({exp.start_date or ''}{' - ' + exp.end_date if exp.end_date else ''})" if (exp.start_date or exp.end_date) else ""
                story.append(Paragraph(f"<b>{exp.job_title}</b> — {exp.company}{date_str if date_str.strip() != '()' else ''}", s_body))
                bullets = exp.key_achievements or ([exp.description] if exp.description else [])
                for b in bullets[:4]:
                    story.append(Paragraph(f"• {b}", s_bullet))

        if profile.projects:
            story.append(Paragraph("KEY TECHNICAL PROJECTS (ATS OPTIMIZED)", s_sec))
            makeover_map = {m.section.replace("Technical Projects / ", ""): m.after_bullet for m in ctx["makeovers"]}
            for proj in profile.projects:
                techs = f" <i>[{', '.join(proj.technologies[:5])}]</i>" if proj.technologies else ""
                story.append(Paragraph(f"<b>{proj.title}</b>{techs}", s_body))
                b_txt = makeover_map.get(proj.title, proj.description)
                if b_txt:
                    story.append(Paragraph(f"• {b_txt}", s_bullet))

        if profile.education:
            story.append(Paragraph("EDUCATION", s_sec))
            for edu in profile.education:
                extras = [x for x in [edu.graduation_year, f"GPA: {edu.grade_or_gpa}" if edu.grade_or_gpa else None] if x]
                ext_txt = f" ({' | '.join(extras)})" if extras else ""
                story.append(Paragraph(f"<b>{edu.degree} in {edu.field_of_study or 'Computer Science'}</b> — {edu.institution}{ext_txt}", s_body))

        doc.build(story)
        buf.seek(0)
        return buf.getvalue()
