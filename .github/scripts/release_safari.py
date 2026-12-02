"""Release acceptance on a remote Mac with native Safari and a disposable pilot store."""
import json
from urllib.request import urlopen

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as ec
from selenium.webdriver.support.ui import WebDriverWait


def main(live_url):
    with webdriver.Safari() as browser:
        print("Native browser:", browser.capabilities["browserName"], browser.capabilities["browserVersion"], flush=True)
        browser.set_window_size(1200, 850)
        wait = WebDriverWait(browser, 20)

        def click(label):
            locator = (By.XPATH, f"//button[normalize-space(.)='{label}' or @aria-label='{label}']")
            wait.until(ec.element_to_be_clickable(locator)).click()

        static = "http://127.0.0.1:8765"
        with urlopen(static + "/api/cases.json") as response:
            cases = json.load(response)
        assert len(cases) >= 2
        browser.get(static + "/?case=" + cases[0]["case_id"])
        current = (By.CSS_SELECTOR, ".topbar h2")
        wait.until(ec.text_to_be_present_in_element(current, cases[0]["title_zh"]))
        target = cases[1]["title_zh"]
        wait.until(ec.element_to_be_clickable((By.XPATH, f"//button[span[text()='{target}']]"))).click()
        wait.until(ec.text_to_be_present_in_element(current, target))
        wait.until(ec.element_to_be_clickable((By.XPATH, "//button[span[text()='导出报告']]")))
        assert browser.find_element(By.CSS_SELECTOR, ".case-button[aria-current='page'] span").text == target
        assert not browser.find_elements(By.XPATH, "//button[normalize-space(.)='重新诊断']")
        details = wait.until(ec.element_to_be_clickable((By.CSS_SELECTOR, ".candidate-details summary")))
        details.click()
        evidence = wait.until(ec.element_to_be_clickable((By.CSS_SELECTOR, ".candidate-details[open] .evidence-tag")))
        evidence_id = evidence.text.strip()
        evidence.click()
        wait.until(ec.visibility_of_element_located((
            By.CSS_SELECTOR, f"#evidence-{evidence_id} .evidence-toggle[aria-expanded='true']",
        )))
        print("Static switching, grouped source evidence, and report action passed", flush=True)

        browser.get(live_url)
        click("导入产线数据")
        click("填入涂布线演练数据")
        click("读取表头")
        click("预览映射结果")
        click("保存映射并导入案例")
        wait.until(ec.visibility_of_element_located((By.CSS_SELECTOR, ".mapping-snapshot summary")))
        click("维修记录与相似案例")
        for label, value in (("处置经过", "复核演练数据"), ("恢复验证或待查事项", "待复查"), ("记录工程师", "Safari 验收")):
            control = (By.XPATH, f"//label[starts-with(normalize-space(.),'{label}')]//*[self::input or self::textarea]")
            wait.until(ec.element_to_be_clickable(control)).send_keys(value)
        click("保存维修结果")
        wait.until(ec.text_to_be_present_in_element((By.TAG_NAME, "body"), "已保存第 1 版维修记录"))
        click("返回诊断")
        wait.until(ec.visibility_of_element_located((By.CSS_SELECTOR, ".mapping-snapshot summary")))
        click("维修记录与相似案例")
        wait.until(ec.text_to_be_present_in_element_value((By.XPATH, "//label[contains(.,'记录工程师')]/input"), "Safari 验收"))
        wait.until(ec.element_to_be_clickable((By.CSS_SELECTOR, ".repair-history summary"))).click()
        wait.until(ec.element_to_be_clickable((By.XPATH, "//button[normalize-space(.)='下载该版诊断原文']")))
        print("Live import, repair save, reopen and archived report control passed", flush=True)


def verify_public_package():
    import hashlib
    import platform
    import subprocess
    import tempfile
    import time
    from pathlib import Path

    url = "https://github.com/Athena-Fusion/ForgePulse/releases/download/v0.4.11/"
    filename = "ForgePulse-0.4.11-macOS-arm64.zip"
    expected = "f946fdf3a54543d8917e30e9b2e0def6237d4b11184918845665ce6313b32f22"
    with tempfile.TemporaryDirectory() as temp:
        dest = Path(temp)
        archive = dest / filename
        with urlopen(url + "SHA256SUMS.txt", timeout=50) as checksum:
            assert checksum.read().decode().split() == [expected, filename]
        with urlopen(url + filename, timeout=90) as response, archive.open("wb") as local:
            while chunk := response.read(1048576):
                local.write(chunk)
        assert archive.stat().st_size == 24363749
        assert hashlib.sha256(archive.read_bytes()).hexdigest() == expected
        print("Public GitHub download matched SHA-256 and size:", expected, archive.stat().st_size, flush=True)
        if platform.machine() != "arm64":
            print("Runner architecture:", platform.machine(), flush=True)
            main("http://127.0.0.1:8766")
            return
        subprocess.run(["ditto", "-x", "-k", archive, dest], check=True)
        launcher = dest / "ForgePulse-0.4.11" / "启动 ForgePulse.command"
        base = "http://127.0.0.1:8767"
        process = subprocess.Popen([str(launcher), "--data-dir", str(dest / "data"), "--no-browser", "--port", "8767"])
        try:
            for _ in range(100):
                assert process.poll() is None
                try:
                    with urlopen(base + "/health", timeout=1) as response:
                        assert json.load(response)["version"] == "0.4.11"
                    break
                except OSError:
                    time.sleep(.2)
            else:
                raise RuntimeError("Published package did not start")
            main(base)
            print("Native Safari accepted the freshly downloaded GitHub package", flush=True)
        finally:
            process.terminate()
            process.wait(timeout=20)


if __name__ == "__main__":
    verify_public_package()
