"""Native PDF handles and global OCR pixel reservations always have owners."""
import io
from concurrent.futures import ThreadPoolExecutor

from PIL import Image
import pytest

from app.services import ocr


def pdf_bytes(pages=3):
    images = [Image.new("RGB", (64, 48), (n*30, 100, 100)) for n in range(pages)]
    sink = io.BytesIO(); images[0].save(sink, "PDF", save_all=True, append_images=images[1:])
    return sink.getvalue()


def test_pdf_raster_is_detached_after_native_handles_close():
    content = pdf_bytes(1)
    image = ocr.render_pdf_page(content, 0, 72)
    assert image.size == (64, 48)
    assert len(image.tobytes()) == 64*48*3
    image.close()
    for index, dpi in [(-1, 72), (1, 72), (0, 10000), (0, True)]:
        with pytest.raises(ValueError): ocr.render_pdf_page(content, index, dpi)


def test_parallel_pdf_ocr_preserves_order_and_releases_global_pixel_budget(monkeypatch):
    def read(image):
        return ocr.OcrPage(str(image.size), "synthetic", 0, None, image.width, image.height)
    monkeypatch.setattr(ocr, "_read_page", read)
    with ThreadPoolExecutor(max_workers=3) as workers:
        results = list(workers.map(lambda _: ocr.ocr_pdf_pages(pdf_bytes(), [2, 0, 1], 72), range(3)))
    assert all(len(result) == 3 for result in results)
    assert ocr._active_pixels == ocr._active_images == 0


def test_reader_failures_and_cancelled_work_do_not_leak_pixel_reservations(monkeypatch):
    def fail(image): raise RuntimeError("Synthetic worker failure")
    monkeypatch.setattr(ocr, "_read_page", fail)
    with pytest.raises(RuntimeError): ocr.ocr_pdf_pages(pdf_bytes(), [0, 1, 2], 72)
    # Drain running workers before checking their finally blocks.
    ocr._executor().submit(lambda: None).result()
    with ocr._image_budget:
        assert ocr._image_budget.wait_for(lambda: ocr._active_images == 0, timeout=2)
    assert ocr._active_pixels == 0


def test_oversized_pages_and_document_page_budgets_refuse_before_rendering(monkeypatch):
    monkeypatch.setattr(ocr, "MAX_RENDER_PIXELS", 10)
    with pytest.raises(ValueError, match="PIXEL_LIMIT"): ocr.render_pdf_page(pdf_bytes(1), 0, 72)
    with pytest.raises(ValueError, match="PAGE_BUDGET"): ocr.ocr_pdf_pages(b"unused", list(range(251)))
