"""Turns a saved InternalSpec or ClientDocument into a downloadable Markdown or PDF file.

MERN parallel: a services/exportService.js using a library like pdfkit.

The idea: each document is first turned into a simple list of "sections"
(heading + optional text, bullets, or table). Then ONE function writes those
sections as Markdown and ONE writes them as a PDF, so both formats always match.
"""

from fpdf import FPDF  # fpdf2 — builds a PDF page by page, like pdfkit in Node

from app.schemas.documents import ClientDocument, InternalSpec


# ---------------------------------------------------------------------------
# internal_spec_sections
# How it works:
#   1. Takes the InternalSpec and lays it out as sections in reading order.
#   2. The feature list and tech stack become tables (dev teams like tables).
#   3. Returns (title, sections) — no formatting decisions yet.
# ---------------------------------------------------------------------------
def internal_spec_sections(spec: InternalSpec):
    feature_rows = []
    for feature in spec.features_in_scope:
        feature_rows.append([
            feature.feature_name,
            feature.description,
            str(feature.frontend_hrs),  # str(5) = String(5) in JS
            str(feature.backend_hrs),
            str(feature.ai_or_integration_hrs),
            str(feature.total_hrs),
        ])

    stack_rows = []
    for layer in spec.tech_stack:
        stack_rows.append([layer.layer, layer.technology, layer.reason])

    # A list of dicts — like an array of plain JS objects
    sections = [
        {"heading": "Executive Summary", "text": spec.executive_summary},
        {"heading": "Goals & Users", "bullets": spec.goals_and_users},
        {
            "heading": "Features In Scope",
            "text": "Hours per feature. FE = frontend, BE = backend, AI = AI or third-party integrations.",
            "table": {
                "columns": ["Feature", "Description", "FE hrs", "BE hrs", "AI hrs", "Total hrs"],
                "rows": feature_rows,
                "widths": [26, 42, 8, 8, 8, 8],  # Relative column widths for the PDF
            },
        },
        {"heading": "Out of Scope", "bullets": spec.features_out_of_scope},
        {
            "heading": "Tech Stack",
            "table": {
                "columns": ["Layer", "Technology", "Why"],
                "rows": stack_rows,
                "widths": [18, 24, 58],
            },
        },
        {
            "heading": "Effort & Timeline",
            "text": f"Total effort: {spec.total_effort_hrs} hours.",
            "bullets": spec.timeline_breakdown,
        },
        {"heading": "Risks & Assumptions", "bullets": spec.risks_and_assumptions},
    ]
    return spec.project_title, sections


# ---------------------------------------------------------------------------
# client_document_sections
# How it works:
#   1. Takes the ClientDocument and lays it out as friendly sections.
#   2. Hours and timeline become one plain sentence.
#   3. Returns (title, sections).
# ---------------------------------------------------------------------------
def client_document_sections(doc: ClientDocument):
    sections = [
        {"heading": "Overview", "text": doc.overview},
        {"heading": "What We Understand You Need", "bullets": doc.what_we_understand_you_need},
        {"heading": "What We Will Build", "bullets": doc.what_we_will_build},
        {"heading": "What Is Not Included", "bullets": doc.what_is_not_included},
        {
            "heading": "Estimated Effort & Timeline",
            "text": f"About {doc.estimated_hours} hours of work, delivered over {doc.estimated_timeline}.",
        },
        {"heading": "Next Steps for Approval", "bullets": doc.next_steps_for_approval},
    ]
    return doc.project_title, sections


# ---------------------------------------------------------------------------
# sections_to_markdown
# How it works:
#   1. Title becomes "# Title", each section heading becomes "## Heading".
#   2. Text is written as a paragraph, bullets as "- item" lines.
#   3. Tables become Markdown pipe tables. Inside a cell, "|" is escaped and
#      line breaks become spaces, since either would break the table.
#   4. Returns one big string.
# ---------------------------------------------------------------------------
def sections_to_markdown(title, sections):
    lines = [f"# {title}", ""]

    for section in sections:
        lines.append(f"## {section['heading']}")  # section['heading'] = section.heading / section["heading"] in JS
        lines.append("")

        if section.get("text"):
            lines.append(section["text"])
            lines.append("")

        bullets = section.get("bullets", [])
        for bullet in bullets:
            lines.append(f"- {bullet}")
        if bullets:
            lines.append("")

        table = section.get("table")
        if table:
            lines.append("| " + " | ".join(table["columns"]) + " |")
            lines.append("|" + " --- |" * len(table["columns"]))  # "abc" * 3 repeats a string, like "abc".repeat(3)
            for row in table["rows"]:
                safe_cells = []
                for cell in row:
                    safe_cells.append(cell.replace("|", "\\|").replace("\n", " "))
                lines.append("| " + " | ".join(safe_cells) + " |")
            lines.append("")

    return "\n".join(lines)


# The built-in PDF fonts only know basic Western characters (Latin-1).
# The AI often writes fancy punctuation, so we swap it for plain versions first.
PDF_CHARACTER_SWAPS = {
    "\u2014": "-", "\u2013": "-", "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',  # — – ‘ ’ “ ”
    "\u2022": "-", "\u2026": "...", "\u2192": "->", "\u2265": ">=", "\u2264": "<=",  # • … → ≥ ≤
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2212": "-",  # Other hyphens/minus (AI models love "pick-up" with these)
    "\u00a0": " ", "\u202f": " ", "\u2009": " ", "\u200b": "",  # Non-breaking, narrow, thin and zero-width spaces
}


# ---------------------------------------------------------------------------
# make_pdf_safe
# How it works:
#   1. Replaces fancy punctuation (— ’ “ … →) with plain keyboard versions.
#   2. Any other character the PDF font can't draw becomes "?" instead of crashing.
# ---------------------------------------------------------------------------
def make_pdf_safe(text):
    for fancy, plain in PDF_CHARACTER_SWAPS.items():  # .items() gives (key, value) pairs, like Object.entries()
        text = text.replace(fancy, plain)
    return text.encode("latin-1", "replace").decode("latin-1")


# ---------------------------------------------------------------------------
# sections_to_pdf
# How it works:
#   1. Starts an A4 PDF with automatic page breaks.
#   2. Writes the title big and bold, then each section: a bold heading,
#      then its text, bullets ("- item", indented) and table.
#   3. Returns the finished PDF as bytes, ready to send as a download.
# ---------------------------------------------------------------------------
def sections_to_pdf(title, sections):
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # new_x="LMARGIN", new_y="NEXT" = after writing, move to the start of the next line
    pdf.set_font("Helvetica", "B", 18)
    pdf.multi_cell(0, 10, make_pdf_safe(title), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    for section in sections:
        pdf.set_font("Helvetica", "B", 13)
        pdf.multi_cell(0, 8, make_pdf_safe(section["heading"]), new_x="LMARGIN", new_y="NEXT")

        pdf.set_font("Helvetica", "", 11)
        if section.get("text"):
            pdf.multi_cell(0, 6, make_pdf_safe(section["text"]), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)

        for bullet in section.get("bullets", []):
            pdf.set_x(pdf.l_margin + 4)  # Indent bullets a little
            pdf.multi_cell(0, 6, "- " + make_pdf_safe(bullet), new_x="LMARGIN", new_y="NEXT")

        table = section.get("table")
        if table:
            pdf.set_font("Helvetica", "", 9)
            # `with` opens the table and closes it automatically at the end of the block
            with pdf.table(col_widths=table["widths"], text_align="LEFT") as pdf_table:
                header = pdf_table.row()  # The first row is drawn bold as the header
                for column in table["columns"]:
                    header.cell(make_pdf_safe(column))
                for row in table["rows"]:
                    pdf_row = pdf_table.row()
                    for cell in row:
                        pdf_row.cell(make_pdf_safe(cell))

        pdf.ln(5)

    return bytes(pdf.output())  # output() gives a bytearray; bytes(...) makes it a plain byte string


# ---------------------------------------------------------------------------
# build_document_file  (the one function the controller calls)
# How it works:
#   1. Turns the saved JSON back into an InternalSpec or ClientDocument.
#   2. Lays it out as sections.
#   3. Writes Markdown or PDF and returns (file_bytes, media_type).
# ---------------------------------------------------------------------------
def build_document_file(doc_type, saved_json, file_format):
    if doc_type == "internal":
        title, sections = internal_spec_sections(InternalSpec.model_validate(saved_json))
    else:
        title, sections = client_document_sections(ClientDocument.model_validate(saved_json))

    if file_format == "pdf":
        return sections_to_pdf(title, sections), "application/pdf"

    markdown_text = sections_to_markdown(title, sections)
    return markdown_text.encode("utf-8"), "text/markdown; charset=utf-8"  # .encode = Buffer.from(text, "utf-8")
