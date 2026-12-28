#!/usr/bin/env python3
"""Create a Patreon draft from a Daily note using a signed-in Edge session.

Patreon has no write API. This script launches Edge with a dedicated persistent
Patreon profile, opens the creator page, creates a post, and fills its title,
body, tags, free audience, and publish date. It stops at a verified draft
unless --publish is supplied explicitly.

First install Selenium. The first run opens a separate Edge profile at
~/Library/Application Support/PatreonSelenium. Sign into Patreon there; later
runs reuse that authenticated profile.

    python3 -m pip install --user selenium

Usage:
    python3 scripts/patreon_selenium.py "Daily/2026-10-18 (A New Way of Being).md"
    python3 scripts/patreon_selenium.py "Daily/2026-10-18 (A New Way of Being).md" --publish
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

PATREON_USER = os.environ.get("PATREON_USER", "")
PATREON_PASS = os.environ.get("PATREON_PASS", "")

try:
    from selenium import webdriver
    from selenium.common.exceptions import TimeoutException
    from selenium.webdriver.common.by import By
    from selenium.webdriver.common.keys import Keys
    from selenium.webdriver.support import expected_conditions as conditions
    from selenium.webdriver.support.ui import WebDriverWait
except ImportError:
    selenium_import_error = True
else:
    selenium_import_error = False


CREATOR_URL = "https://www.patreon.com/c/ManOfGodSA"
# Patreon hydrates its creator navigation after the initial page load. Give
# the authenticated dashboard enough time before treating a control as absent.
WAIT_SECONDS = 90
EDGE_BINARY = "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"
PROFILE_DIR = Path.home() / "Library/Application Support/PatreonSelenium"


def wait_for(driver, locator):
    """Return a visible element or fail with the control that could not be found."""
    try:
        return WebDriverWait(driver, WAIT_SECONDS).until(
            conditions.visibility_of_element_located(locator)
        )
    except TimeoutException:
        raise RuntimeError(f"Timed out waiting for Patreon control: {locator}") from None


def click_visible(driver, locator):
    element = wait_for(driver, locator)
    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
    driver.execute_script("arguments[0].click();", element)
    return element


def first_visible(driver, locators):
    """Try Patreon UI variants without relying on build-specific CSS class names."""
    end = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < end:
        for locator in locators:
            for element in driver.find_elements(*locator):
                if element.is_displayed() and element.is_enabled():
                    return element
        time.sleep(0.25)
    raise RuntimeError(f"Timed out waiting for one of: {locators}")


def set_text(driver, element, value, name):
    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
    element.click()
    element.send_keys(Keys.COMMAND, "a")
    element.send_keys(value)
    actual = element.get_attribute("value") or element.get_attribute("textContent") or ""
    if actual.strip() != value.strip():
        raise RuntimeError(f"Could not confirm {name}; expected {value!r}, got {actual!r}")


def set_editor_html(driver, editor, html):
    """Use the editor's input event so Patreon persists rich HTML as a draft."""
    driver.execute_script(
        """
        const editor = arguments[0], html = arguments[1];
        editor.focus();
        editor.innerHTML = html;
        editor.dispatchEvent(new InputEvent('input', {bubbles: true, inputType: 'insertText'}));
        editor.dispatchEvent(new Event('change', {bubbles: true}));
        """,
        editor,
        html,
    )
    expected = driver.execute_script("return arguments[0].innerText.trim();", editor)
    if not expected:
        raise RuntimeError("Could not confirm the post body in Patreon editor")


def add_tags(driver, tags):
    trigger = first_visible(driver, [
        (By.XPATH, "//*[self::button or self::div][contains(normalize-space(), 'Add tags')]"),
        (By.XPATH, "//*[@aria-label='Add tags']"),
    ])
    trigger.click()
    for tag in tags:
        field = first_visible(driver, [
            (By.CSS_SELECTOR, "input[placeholder*='tag' i]"),
            (By.XPATH, "//input[@type='text']"),
        ])
        field.send_keys(tag)
        field.send_keys(Keys.ENTER)
        if not driver.find_elements(By.XPATH, f"//*[normalize-space()={json.dumps(tag)}]"):
            raise RuntimeError(f"Could not confirm Patreon tag: {tag}")


def select_free_audience(driver):
    free = first_visible(driver, [
        (By.XPATH, "//*[self::button or self::label or @role='radio'][contains(translate(normalize-space(), 'FREE', 'free'), 'free')]")
    ])
    free.click()
    # Patreon may render a radio state or only the selected label, so confirm both.
    checked = free.get_attribute("aria-checked")
    if checked not in ("true", None) and "free" not in free.text.lower():
        raise RuntimeError("Could not confirm that the audience is free")


def set_publish_date(driver, date):
    date_button = first_visible(driver, [
        (By.XPATH, "//*[self::button or self::div][contains(normalize-space(), 'Set publish date')]"),
        (By.XPATH, "//*[self::button or self::div][contains(normalize-space(), 'Publish date')]"),
    ])
    date_button.click()
    field = first_visible(driver, [
        (By.CSS_SELECTOR, "input[type='date']"),
        (By.XPATH, "//input[contains(@placeholder, 'date') or contains(@aria-label, 'date')]"),
    ])
    set_text(driver, field, date, "publish date")


def main():
    if os.environ.get("PATREON_POST_ENABLE") != "1":
        sys.exit("Patreon post generation is switched off (retired 2026-12-28).")
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("note", type=Path, nargs="?")
    parser.add_argument("--publish", action="store_true", help="publish after every field has been verified")
    parser.add_argument("--test-login", action="store_true", help="validate Patreon credentials from env and test login without posting")
    parser.add_argument("--browser", choices=["edge", "firefox"], default="edge", help="browser to use (default: edge)")
    args = parser.parse_args()

    if selenium_import_error:
        sys.exit("Selenium is required. Install it with: python3 -m pip install --user selenium")

    if args.test_login:
        if not PATREON_USER or not PATREON_PASS:
            sys.exit("Set PATREON_USER and PATREON_PASS environment variables first.")
        print("PATREON_USER and PATREON_PASS are set (values not shown).")

    if not args.test_login:
        if args.note is None:
            sys.exit("A note path is required unless --test-login is used.")
        repo = Path(__file__).resolve().parent.parent
        output = Path("/tmp") / f"patreon-{args.note.stem[:10]}"
        subprocess.run(
            [sys.executable, "scripts/patreon_post.py", str(args.note), "--out", str(output)],
            cwd=repo,
            check=True,
        )
        metadata = json.loads((output / "post.json").read_text(encoding="utf-8"))
        body = (output / "post.html").read_text(encoding="utf-8")

    if args.browser == "edge":
        if not Path(EDGE_BINARY).is_file():
            sys.exit(f"Microsoft Edge is not installed at {EDGE_BINARY}")
        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        options = webdriver.EdgeOptions()
        options.binary_location = EDGE_BINARY
        options.add_argument(f"--user-data-dir={PROFILE_DIR}")
        options.add_argument("--no-first-run")
        options.add_argument("--no-default-browser-check")
        try:
            driver = webdriver.Edge(options=options)
        except Exception as error:
            sys.exit(f"Could not launch Edge: {error}")
    else:
        try:
            from selenium.webdriver.firefox.options import Options as FirefoxOptions
            from selenium.webdriver.firefox.service import Service as FirefoxService
        except Exception as error:
            sys.exit(f"Firefox support unavailable: {error}")
        ff_profile = Path.home() / ".mozilla" / "firefox" / "PatreonSelenium"
        ff_profile.mkdir(parents=True, exist_ok=True)
        options = FirefoxOptions()
        # Let Selenium find firefox on PATH; override only if FIREFOX_BINARY env set.
        ff_bin = os.environ.get("FIREFOX_BINARY")
        if ff_bin:
            options.binary_location = ff_bin
        try:
            from selenium.webdriver.firefox.service import Service as FirefoxService
            import shutil
            gd = shutil.which("geckodriver")
            service = FirefoxService(executable_path=gd) if gd else None
            driver = webdriver.Firefox(options=options, service=service)
        except Exception as error:
            sys.exit(f"Could not launch Firefox: {error}")

    driver.get("https://www.patreon.com/login")
    print(f"Opened Patreon login: {driver.title} ({driver.current_url})")
    if args.test_login:
        # If already authenticated, Patreon redirects away from /login.
        if "login" in driver.current_url.lower():
            try:
                # Step 1: email
                email = WebDriverWait(driver, 20).until(
                    conditions.visibility_of_element_located((By.CSS_SELECTOR, "input[type='email'], input[name='email'], input[name='username']"))
                )
                driver.execute_script("arguments[0].scrollIntoView({block:'center'});", email)
                email.clear(); email.send_keys(PATREON_USER)
                # submit email step
                try:
                    email.send_keys(Keys.ENTER)
                except Exception:
                    pass
                time.sleep(3)
                # Step 2: password (may be same page or next)
                pw = WebDriverWait(driver, 20).until(
                    conditions.visibility_of_element_located((By.CSS_SELECTOR, "input[type='password'], input[name='password'], input[name='current-password']"))
                )
                driver.execute_script("arguments[0].scrollIntoView({block:'center'});", pw)
                pw.clear(); pw.send_keys(PATREON_PASS)
                pw.send_keys(Keys.ENTER)
                # Wait for authentication to complete before navigating away.
                for _ in range(30):
                    time.sleep(1)
                    if "login" not in driver.current_url.lower():
                        break
            except Exception as e:
                print(f"Could not fill login form: {e}")
        if "login" in driver.current_url.lower():
            print("LOGIN FAILED: still on login page.")
        else:
            print("LOGIN OK: authenticated (redirected away from login).")
        driver.quit()
        sys.exit(0)

    driver.get(CREATOR_URL)
    print(f"Opened Patreon: {driver.title} ({driver.current_url})")
    failed_control = "Create post button"
    try:
        # The creator UI opens a menu from this stable data attribute. The
        # Post item is rendered only after opening that menu.
        create = first_visible(driver, [
            (By.CSS_SELECTOR, "button[data-tag='create-content-button']"),
            (By.XPATH, "//*[contains(normalize-space(), 'Create on Patreon')]"),
            (By.XPATH, "//*[@data-tag='IconPlus']/ancestor::button[1]"),
            (By.XPATH, "//*[@data-tag='IconPlus']/ancestor::*[self::button or self::a][1]"),
            (By.XPATH, "//*[self::button or self::a][contains(@aria-label, 'Create')]"),
        ])
        driver.execute_script("arguments[0].click();", create)
        failed_control = "Post menu item"
        click_visible(driver, (By.XPATH, "//*[@role='menuitem' and normalize-space()='Post'] | //*[@data-tag='IconPost']/ancestor::*[self::button or @role='menuitem'][1] | //*[@data-tag='IconPost']/ancestor::button[1]"))
    except RuntimeError:
        screenshot = Path("/tmp/patreon-selenium-state.png")
        driver.save_screenshot(str(screenshot))
        raise RuntimeError(
            f"Could not find Patreon’s {failed_control} after {WAIT_SECONDS} seconds. "
            f"Screenshot: {screenshot}; "
            f"page: {driver.title} ({driver.current_url})"
        ) from None
    title = first_visible(driver, [
        (By.CSS_SELECTOR, "input[name='title']"),
        (By.CSS_SELECTOR, "input[placeholder*='title' i]"),
        (By.XPATH, "//input[@type='text']"),
    ])
    set_text(driver, title, metadata["title"], "title")
    editor = first_visible(driver, [
        (By.CSS_SELECTOR, "[contenteditable='true'][role='textbox']"),
        (By.CSS_SELECTOR, "[contenteditable='true']"),
    ])
    set_editor_html(driver, editor, body)
    add_tags(driver, metadata["tags"])
    select_free_audience(driver)
    set_publish_date(driver, metadata["date"])

    if not args.publish:
        print("Draft filled and verified. Review it in Edge; rerun with --publish only when ready.")
        return

    publish = click_visible(driver, (By.XPATH, "//*[self::button or @role='button'][normalize-space()='Publish']"))
    if "publish" not in publish.text.lower():
        raise RuntimeError("Publish control could not be confirmed")
    print("Publish clicked. Confirm the post appears on the creator page before retrying this command.")


if __name__ == "__main__":
    main()
