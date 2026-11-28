"""Write the example source PDFs: a 2025 survey and its revised 2026 edition.

Run `python examples/make_sources.py` from the repository root. The PDFs use only the
standard Helvetica font, so no dependency is needed to create them.
"""

from pathlib import Path


def escape(text):
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def write_pdf(path, pages):
    """Write a minimal PDF with one block of Latin-1 text lines per page."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None,
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    kids = []
    for lines in pages:
        body = "BT /F1 11 Tf 14 TL 56 780 Td " + " ".join(f"({escape(line)}) Tj T*" for line in lines) + " ET"
        stream = body.encode("latin-1")
        objects.append(f"<< /Length {len(stream)} >>\nstream\n".encode("latin-1") + stream + b"\nendstream")
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {len(objects)} 0 R "
                       "/Resources << /Font << /F1 3 0 R >> >> >>")
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(out))
        data = obj if isinstance(obj, bytes) else obj.encode("latin-1")
        out += f"{number} 0 obj\n".encode() + data + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    Path(path).write_bytes(bytes(out))


SURVEY_2025 = [
    ["Urban Cycling Survey 2025", "",
     "Summary", "Bicycle trips in the city centre grew by 18 percent between 2022 and 2024.",
     "Most new trips were commutes shorter than five kilometres."],
    ["Safety", "",
     "Reported collisions involving cyclists fell by 7 percent after the",
     "protected lanes opened on the riverside avenue.",
     "Night-time collisions did not change significantly."],
]

SURVEY_2026 = [
    ["Urban Cycling Survey 2026 (revised edition)", "",
     "Summary", "Bicycle trips in the city centre grew by 21 percent between 2022 and 2025.",
     "Most new trips were commutes shorter than five kilometres."],
    ["Method", "", "Counts come from twelve automatic counters and a household survey."],
    ["Safety", "",
     "Reported collisions involving cyclists fell by 7 percent after the",
     "protected lanes opened on the riverside avenue.",
     "Night-time collisions fell slightly but the change is within the margin of error."],
]

if __name__ == "__main__":
    folder = Path(__file__).resolve().parent / "cycling"
    write_pdf(folder / "sources" / "cycling-survey.pdf", SURVEY_2025)
    write_pdf(folder / "updates" / "cycling-survey.pdf", SURVEY_2026)
    print("wrote", folder)
