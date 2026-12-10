"""Generador mínimo de PDFs de prueba (sin dependencias externas)."""

from __future__ import annotations

from collections.abc import Sequence


def build_pdf(pages: Sequence[str]) -> bytes:
    """Construye un PDF válido de una página por texto, con fuente Helvetica."""
    if not pages:
        raise ValueError("se necesita al menos una página")
    objects: dict[int, bytes] = {}
    font_id = 3 + 2 * len(pages)
    kids = " ".join(f"{3 + 2 * index} 0 R" for index in range(len(pages)))
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode("ascii")
    for index, text in enumerate(pages):
        page_id = 3 + 2 * index
        content_id = page_id + 1
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_id} 0 R "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>"
        ).encode("ascii")
        objects[content_id] = (
            b"<< /Length "
            + str(len(stream)).encode("ascii")
            + b" >>\nstream\n"
            + stream
            + b"\nendstream"
        )
    objects[font_id] = (
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    )

    document = bytearray(b"%PDF-1.4\n")
    offsets: dict[int, int] = {}
    for object_id in sorted(objects):
        offsets[object_id] = len(document)
        document += f"{object_id} 0 obj\n".encode("ascii")
        document += objects[object_id]
        document += b"\nendobj\n"

    xref_offset = len(document)
    maximum = max(objects)
    document += f"xref\n0 {maximum + 1}\n".encode("ascii")
    document += b"0000000000 65535 f \n"
    for object_id in range(1, maximum + 1):
        document += f"{offsets[object_id]:010d} 00000 n \n".encode("ascii")
    document += (
        f"trailer\n<< /Size {maximum + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n"
    ).encode("ascii")
    return bytes(document)
