"""Browser test (needs: pip install playwright && playwright install chromium).
Skipped automatically if Playwright / Chromium are not installed.  Run: pytest -q test_ui.py"""
import socket, threading, time
import pytest
sync_api = pytest.importorskip("playwright.sync_api")
from server import create_server


@pytest.fixture(scope="module")
def page():
    srv = create_server(port=0); port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception:
            pytest.skip("chromium not installed")
        pg = browser.new_page(); pg.goto(f"http://127.0.0.1:{port}/")
        yield pg
        browser.close()
    srv.shutdown()


def test_check_button_works_without_typing_and_does_not_duplicate(page):
    ed = page.locator("#editor"); ed.fill("I lovv python lovv")   # fill() fires one input event
    page.get_by_role("button", name="Check spelling").click(); page.wait_for_timeout(500)
    assert page.locator("#checkResults .word-chip").count() == 1   # only wrong words, each once
    page.get_by_role("button", name="Check spelling").click(); page.wait_for_timeout(500)
    assert page.locator("#checkResults .word-chip").count() == 1   # not doubled
    assert "lovv" in page.locator("#checkResults .word-chip").inner_text()


def test_typing_then_check_lists_only_wrong_words(page):
    ed = page.locator("#editor"); ed.fill(""); ed.click()
    ed.press_sequentially("I love lovv and pythno", delay=10); page.wait_for_timeout(500)
    page.get_by_role("button", name="Check spelling").click(); page.wait_for_timeout(500)
    assert page.locator("#checkResults .word-chip").count() == 2   # many keystrokes, still 2 wrong words


def test_all_correct_text_shows_ok_message(page):
    ed = page.locator("#editor"); ed.fill("I love python")
    page.get_by_role("button", name="Check spelling").click(); page.wait_for_timeout(500)
    assert page.locator("#checkResults .word-chip").count() == 0
    assert "No spelling mistakes" in page.locator("#checkResults").inner_text()


def test_popup_completes_and_inserts_word(page):
    ed = page.locator("#editor"); ed.fill(""); ed.click()
    ed.press_sequentially("I love beaut", delay=20); page.wait_for_timeout(600)
    assert page.locator(".ac-group").all_inner_texts() == ["AUTOCOMPLETE"]
    page.locator(".ac-item", has_text="beautiful").first.click()
    assert ed.input_value() == "I love beautiful "


def test_typo_shows_fix_and_keyboard_pick(page):
    ed = page.locator("#editor"); ed.fill(""); ed.click()
    ed.press_sequentially("pythno", delay=20); page.wait_for_timeout(600)
    assert page.locator(".ac-group").all_inner_texts() == ["DID YOU MEAN?"]
    page.keyboard.press("ArrowDown"); page.keyboard.press("Enter")
    assert ed.input_value() == "python "


def test_misspelled_word_is_underlined_and_click_fixes_it(page):
    ed = page.locator("#editor"); ed.fill("I lovv you"); ed.press("End")
    ed.press("Space"); ed.press("Backspace"); page.wait_for_timeout(600)
    assert page.locator("#backdrop mark").all_inner_texts() == ["lovv"]
    box = page.locator("#backdrop mark").bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2); page.wait_for_timeout(500)
    page.locator(".ac-item", has_text="love").first.click()
    assert ed.input_value() == "I love you"


SIZES = [(1366, 768), (1280, 600), (1024, 700), (390, 700), (360, 560)]


@pytest.mark.parametrize("w,h", SIZES)
def test_everything_fits_in_one_screen(page, w, h):
    page.set_viewport_size({"width": w, "height": h})
    ed = page.locator("#editor")
    long_text = " ".join(["lovv pythno stidy"] * 6 + ["a perfectly fine sentence goes here"] * 60)
    ed.fill(long_text)                                            # far more text than fits
    page.get_by_role("button", name="Check spelling").click(); page.wait_for_timeout(600)
    sizes = page.evaluate("[document.documentElement.scrollHeight, innerHeight, document.documentElement.scrollWidth, innerWidth]")
    assert sizes[0] <= sizes[1] and sizes[2] <= sizes[3], sizes   # no page scrolling, either direction
    for sel in ["#editor", "#checkButton", "#status"]:
        box = page.locator(sel).bounding_box()
        assert box and box["y"] >= 0 and box["y"] + box["height"] <= h + 1, (sel, box)
    assert page.evaluate("document.getElementById('editor').scrollHeight > document.getElementById('editor').clientHeight")


def test_underlines_follow_scrolling_in_long_text(page):
    page.set_viewport_size({"width": 1100, "height": 700})
    ed = page.locator("#editor")
    ed.fill("\n".join(f"line {i} okay" for i in range(60)) + "\nthe lovv word")
    ed.evaluate("e => { e.scrollTop = e.scrollHeight; e.dispatchEvent(new Event('scroll')) }")
    ed.press("Control+End"); ed.press("Space"); ed.press("Backspace"); page.wait_for_timeout(700)
    mark = page.locator("#backdrop mark")
    assert mark.all_inner_texts() == ["lovv"]
    mb = mark.bounding_box(); eb = ed.bounding_box()
    assert eb["y"] <= mb["y"] <= eb["y"] + eb["height"]          # underline is inside the visible text area


def test_popup_stays_on_screen_near_the_bottom(page):
    page.set_viewport_size({"width": 1100, "height": 600})
    ed = page.locator("#editor"); ed.fill("hello\n" * 30); ed.click(); ed.press("Control+End")
    ed.press_sequentially("progr", delay=20); page.wait_for_timeout(700)
    pb = page.locator("#popup").bounding_box()
    assert pb and pb["y"] >= 0 and pb["y"] + pb["height"] <= 600 + 1, pb
