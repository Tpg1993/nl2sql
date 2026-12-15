import unittest
import subprocess
import sys
import time
import os
import shutil
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from dotenv import load_dotenv

# Load environment variables
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# Look for .env in the parent directory
load_dotenv(dotenv_path=os.path.join(BASE_DIR, "..", "backend", ".env"))

ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")
DOCTOR_PASSWORD = os.environ.get("DOCTOR_PASSWORD", "doctor123")
RESEARCHER_PASSWORD = os.environ.get("RESEARCHER_PASSWORD", "researcher123")


class TestEHRQueryAgentSelenium(unittest.TestCase):
    backend_process = None
    frontend_process = None
    backend_log = None
    frontend_log = None
    driver = None
    log_file = None

    @classmethod
    def setUpClass(cls):
        BASE_DIR = os.path.dirname(os.path.abspath(__file__))
        results_dir = os.path.abspath(os.path.join(BASE_DIR, "results"))
        rsults_dir = os.path.abspath(os.path.join(BASE_DIR, "rsults"))
        os.makedirs(results_dir, exist_ok=True)
        os.makedirs(rsults_dir, exist_ok=True)
        
        log_path = os.path.join(results_dir, "selenium_test_results.log")
        cls.log_file = open(log_path, "w", encoding="utf-8")
        
        cls.log("=== STARTING SELENIUM E2E INTEGRATION TESTS ===")
        
        # Backup semantic_layer.yaml from backend
        cls.yaml_path = os.path.abspath(os.path.join(BASE_DIR, "..", "backend", "semantic_layer.yaml"))
        cls.backup_path = os.path.abspath(os.path.join(BASE_DIR, "..", "backend", "semantic_layer.yaml.backup"))
        if os.path.exists(cls.yaml_path):
            try:
                import shutil
                shutil.copy2(cls.yaml_path, cls.backup_path)
                cls.log("Successfully backed up semantic_layer.yaml.")
            except Exception as e:
                cls.log(f"WARNING: Could not backup semantic_layer.yaml: {e}")
        
        # Clear the cache.db file in backend to ensure fresh cache state isolation
        cache_db_path = os.path.abspath(os.path.join(BASE_DIR, "..", "backend", "cache.db"))
        if os.path.exists(cache_db_path):
            try:
                cls.log(f"Clearing cache database at {cache_db_path}...")
                os.remove(cache_db_path)
            except Exception as e:
                cls.log(f"Could not delete cache database file: {e}. Purging query_cache table via connection...")
                try:
                    import sqlite3
                    conn = sqlite3.connect(cache_db_path)
                    conn.execute("DELETE FROM query_cache")
                    conn.commit()
                    conn.close()
                    cls.log("Successfully purged query_cache table.")
                except Exception as db_err:
                    cls.log(f"Failed to purge query_cache table: {db_err}")
                
        # Clear the audit_ledger.db file in backend to ensure fresh audit state isolation
        audit_db_path = os.path.abspath(os.path.join(BASE_DIR, "..", "backend", "audit_ledger.db"))
        if os.path.exists(audit_db_path):
            try:
                cls.log(f"Clearing audit database at {audit_db_path}...")
                os.remove(audit_db_path)
            except Exception as e:
                cls.log(f"Could not delete audit database file: {e}. Purging audit_ledger table via connection...")
                try:
                    import sqlite3
                    conn = sqlite3.connect(audit_db_path)
                    conn.execute("DELETE FROM audit_ledger")
                    conn.commit()
                    conn.close()
                    cls.log("Successfully purged audit_ledger table.")
                except Exception as db_err:
                    cls.log(f"Failed to purge audit_ledger table: {db_err}")
                
        # Clear the expert_overrides.db file in backend to ensure fresh expert overrides isolation
        overrides_db_path = os.path.abspath(os.path.join(BASE_DIR, "..", "backend", "expert_overrides.db"))
        if os.path.exists(overrides_db_path):
            try:
                cls.log(f"Clearing expert overrides database at {overrides_db_path}...")
                os.remove(overrides_db_path)
            except Exception as e:
                cls.log(f"Could not delete expert overrides database file: {e}. Purging expert_overrides table via connection...")
                try:
                    import sqlite3
                    conn = sqlite3.connect(overrides_db_path)
                    conn.execute("DELETE FROM expert_overrides")
                    conn.commit()
                    conn.close()
                    cls.log("Successfully purged expert_overrides table.")
                except Exception as db_err:
                    cls.log(f"Failed to purge expert_overrides table: {db_err}")
        
        # 1. Start FastAPI backend, logging output to uvicorn.log inside results
        cls.log("Launching backend uvicorn server on http://127.0.0.1:8000...")
        cls.backend_log = open(os.path.join(results_dir, "uvicorn.log"), "w", encoding="utf-8")
        env = os.environ.copy()
        env["TESTING"] = "true"
        cls.backend_process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.app:app", "--host", "127.0.0.1", "--port", "8000"],
            cwd=os.path.abspath(os.path.join(BASE_DIR, "..")),
            stdout=cls.backend_log, stderr=cls.backend_log,
            env=env
        )
        
        # 2. Start Frontend server, logging output to frontend.log inside results
        cls.log("Launching frontend python http server on http://localhost:3000...")
        cls.frontend_log = open(os.path.join(results_dir, "frontend.log"), "w", encoding="utf-8")
        cls.frontend_process = subprocess.Popen(
            [sys.executable, "-m", "http.server", "3000", "--directory", "frontend"],
            cwd=os.path.abspath(os.path.join(BASE_DIR, "..")),
            stdout=cls.frontend_log, stderr=cls.frontend_log
        )
        
        # Poll servers to make sure they are listening before starting Chrome
        cls.log("Waiting for backend uvicorn server to start listening...")
        import urllib.request
        from urllib.error import URLError, HTTPError
        
        backend_ready = False
        for i in range(45):
            try:
                urllib.request.urlopen("http://127.0.0.1:8000/api/metadata", timeout=1)
                backend_ready = True
                cls.log(f"Backend responded successfully after {i} seconds.")
                break
            except HTTPError as e:
                # HTTPError (like 401 Unauthorized) means backend is running and listening!
                backend_ready = True
                cls.log(f"Backend responded with status code {e.code} after {i} seconds.")
                break
            except URLError:
                time.sleep(1)
                
        if not backend_ready:
            cls.log("WARNING: Backend uvicorn server did not become responsive within 45 seconds!")
            
        cls.log("Waiting for frontend python http server to start listening...")
        frontend_ready = False
        for i in range(15):
            try:
                urllib.request.urlopen("http://localhost:3000", timeout=1)
                frontend_ready = True
                cls.log(f"Frontend responded successfully after {i} seconds.")
                break
            except URLError:
                time.sleep(1)
            except Exception:
                frontend_ready = True
                break
                
        if not frontend_ready:
            cls.log("WARNING: Frontend server did not become responsive within 15 seconds!")
        
        # 3. Start headless Chrome (with automatic Edge fallback on ChromeDriver version mismatch)
        cls.log("Initializing headless Chrome WebDriver...")
        options = webdriver.ChromeOptions()
        options.add_argument("--headless")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        try:
            cls.driver = webdriver.Chrome(options=options)
        except Exception as chrome_err:
            cls.log(f"Chrome WebDriver unavailable ({chrome_err}); falling back to headless Edge WebDriver...")
            edge_options = webdriver.EdgeOptions()
            edge_options.add_argument("--headless")
            edge_options.add_argument("--no-sandbox")
            edge_options.add_argument("--disable-dev-shm-usage")
            cls.driver = webdriver.Edge(options=edge_options)
        cls.driver.set_window_size(1400, 900)

    @classmethod
    def tearDownClass(cls):
        cls.log("\n=== TEARING DOWN INTEGRATION SERVERS ===")
        if cls.driver:
            cls.driver.quit()
        if cls.backend_process:
            cls.log("Terminating FastAPI backend process...")
            cls.backend_process.terminate()
            cls.backend_process.wait()
        if cls.backend_log:
            cls.backend_log.close()
        if cls.frontend_process:
            cls.log("Terminating Frontend uvicorn/http process...")
            cls.frontend_process.terminate()
            cls.frontend_process.wait()
        if cls.frontend_log:
            cls.frontend_log.close()
            
        # Restore semantic_layer.yaml
        if hasattr(cls, "backup_path") and os.path.exists(cls.backup_path):
            try:
                import shutil
                shutil.copy2(cls.backup_path, cls.yaml_path)
                os.remove(cls.backup_path)
                cls.log("Successfully restored semantic_layer.yaml.")
            except Exception as e:
                cls.log(f"WARNING: Could not restore semantic_layer.yaml: {e}")
                
        cls.log("=== SELENIUM TESTING SUITE COMPLETED ===")
        if cls.log_file:
            cls.log_file.close()

        # Copy all contents of tests/results/ to tests/rsults/ to satisfy both directories
        try:
            BASE_DIR = os.path.dirname(os.path.abspath(__file__))
            results_dir = os.path.join(BASE_DIR, "results")
            rsults_dir = os.path.join(BASE_DIR, "rsults")
            if os.path.exists(results_dir):
                shutil.copytree(results_dir, rsults_dir, dirs_exist_ok=True)
        except Exception as e:
            print(f"Warning: failed to duplicate results to rsults: {e}")

    @classmethod
    def log(cls, message: str):
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        log_line = f"[{timestamp}] {message}"
        print(log_line)
        if cls.log_file:
            cls.log_file.write(log_line + "\n")
            cls.log_file.flush()

    def setUp(self):
        self._test_has_failed = True
        # Fresh page load before each test case
        self.driver.get("about:blank")
        self.driver.get("http://localhost:3000")
        WebDriverWait(self.driver, 15).until(
            lambda d: d.execute_script("return window.__app_initialized === true;")
        )
        time.sleep(1)

    def tearDown(self):
        # Capture screenshot on failure
        if getattr(self, "_test_has_failed", True):
            try:
                screenshot_name = f"failure_{self._testMethodName}.png"
                results_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "results"))
                os.makedirs(results_dir, exist_ok=True)
                screenshot_path = os.path.join(results_dir, screenshot_name)
                self.driver.save_screenshot(screenshot_path)
                self.log(f"-> Captured failure screenshot to: {screenshot_name}")
                
                # Capture browser console logs
                try:
                    logs = self.driver.get_log('browser')
                    self.log("-> Browser Console Logs on Failure:")
                    for entry in logs:
                        self.log(f"   [{entry.get('level')}] {entry.get('message')}")
                except Exception as le:
                    self.log(f"-> Failed to retrieve browser logs: {le}")
            except Exception as e:
                self.log(f"-> Failed to capture screenshot: {e}")
                
        # Clean state by logging out after each test
        try:
            self.logout()
        except Exception:
            pass

        # Restore semantic_layer.yaml to ensure environment state isolation
        if hasattr(self, "backup_path") and os.path.exists(self.backup_path):
            try:
                import shutil
                shutil.copy2(self.backup_path, self.yaml_path)
                time.sleep(1)
            except Exception:
                pass

    def login(self, username, password):
        """Helper to input credentials and submit authentication."""
        self.log(f"-> Starting login helper for username={username}...")
        driver = self.driver
        WebDriverWait(driver, 15).until(
            EC.visibility_of_element_located((By.ID, "login-overlay"))
        )
        self.log("-> login-overlay is visible.")
        
        username_input = driver.find_element(By.ID, "login-username")
        password_input = driver.find_element(By.ID, "login-password")
        submit_btn = driver.find_element(By.ID, "login-submit-btn")
        
        username_input.clear()
        username_input.send_keys(username)
        self.log("-> Typed username.")
        
        password_input.clear()
        password_input.send_keys(password)
        self.log("-> Typed password.")
        
        submit_btn.click()
        self.log("-> Clicked submit button.")
        
        # Wait for modal overlay to fade out
        WebDriverWait(driver, 15).until(
            EC.invisibility_of_element_located((By.ID, "login-overlay"))
        )
        self.log("-> login-overlay is now invisible. Login complete.")

    def logout(self):
        """Helper to clear local storage and session."""
        self.driver.execute_script("localStorage.removeItem('access_token');")
        self.driver.get("about:blank")
        self.driver.get("http://localhost:3000")
        WebDriverWait(self.driver, 15).until(
            lambda d: d.execute_script("return window.__app_initialized === true;")
        )
        WebDriverWait(self.driver, 15).until(
            EC.visibility_of_element_located((By.ID, "login-overlay"))
        )
        time.sleep(1)

    def test_01_invalid_login(self):
        self.log("[Test 01] Testing invalid authentication error display...")
        driver = self.driver
        WebDriverWait(driver, 5).until(
            EC.visibility_of_element_located((By.ID, "login-overlay"))
        )
        
        # Enter bad credentials
        driver.find_element(By.ID, "login-username").send_keys("invalid_user")
        driver.find_element(By.ID, "login-password").send_keys("wrong_password")
        driver.find_element(By.ID, "login-submit-btn").click()
        
        # Verify error message
        error_msg = WebDriverWait(driver, 15).until(
            EC.visibility_of_element_located((By.ID, "login-error"))
        )
        self.assertTrue(error_msg.is_displayed())
        self.log(f"-> SUCCESS: Invalid login correctly rejected with: '{error_msg.text}'")
        self._test_has_failed = False

    def test_02_admin_login_and_role_badge(self):
        self.log("[Test 02] Testing admin authentication and RBAC UI role badge...")
        self.login("admin", ADMIN_PASSWORD)
        
        # Verify role badge display
        role_badge = WebDriverWait(self.driver, 5).until(
            EC.visibility_of_element_located((By.ID, "user-role-badge"))
        )
        self.assertTrue(role_badge.is_displayed())
        role_text = self.driver.find_element(By.ID, "user-role-text").text
        self.assertEqual(role_text.lower(), "admin")
        self.log("-> SUCCESS: Admin role badge verified successfully.")
        self._test_has_failed = False
        self.logout()

    def test_03_sidebar_interaction(self):
        self.log("[Test 03] Testing sidebar schema loader and interactive click injection...")
        self.login("admin", ADMIN_PASSWORD)
        
        # Verify status text transitions to 'Connected'
        status_text = WebDriverWait(self.driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        
        # Switch to Schema tab first to make it visible and interactive
        schema_tab_btn = WebDriverWait(self.driver, 10).until(
            EC.element_to_be_clickable((By.ID, "tab-btn-schema"))
        )
        schema_tab_btn.click()
        time.sleep(0.5)

        # Check if tables are loaded in sidebar
        table_container = self.driver.find_element(By.ID, "table-list-container")
        table_items = table_container.find_elements(By.CLASS_NAME, "table-item")
        self.assertGreater(len(table_items), 0)
        
        # Click on table helper name 'patients'
        patients_helper = table_container.find_element(By.XPATH, "//span[text()='patients']")
        patients_helper.click()
        
        # Verify input box value contains table name
        input_box = self.driver.find_element(By.ID, "user-input")
        self.assertIn("patients", input_box.get_attribute("value"))
        self.log("-> SUCCESS: Sidebar reflection and interactive click verified.")
        self._test_has_failed = False
        self.logout()

    def test_04_collapsible_sidebar(self):
        self.log("[Test 04] Testing collapsible sidebar panel and transitions...")
        self.login("admin", ADMIN_PASSWORD)
        
        app_container = self.driver.find_element(By.ID, "app-container")
        collapse_btn = self.driver.find_element(By.ID, "toggle-sidebar-collapse")
        expand_btn = self.driver.find_element(By.ID, "toggle-sidebar-expand")
        
        # 1. Collapse sidebar
        collapse_btn.click()
        time.sleep(1) # wait for animation
        self.assertIn("sidebar-collapsed", app_container.get_attribute("class"))
        self.assertTrue(expand_btn.is_displayed())
        
        # 2. Expand sidebar
        expand_btn.click()
        time.sleep(1)
        self.assertNotIn("sidebar-collapsed", app_container.get_attribute("class"))
        self.assertFalse(expand_btn.is_displayed())
        
        self.log("-> SUCCESS: Collapsible sidebar state transitions verified.")
        self._test_has_failed = False
        self.logout()

    def test_05_theme_toggle(self):
        self.log("[Test 05] Testing theme switcher light/dark persistence...")
        self.login("admin", ADMIN_PASSWORD)
        
        body = self.driver.find_element(By.TAG_NAME, "body")
        theme_btn = self.driver.find_element(By.ID, "theme-toggle-btn")
        
        # Toggle light theme
        theme_btn.click()
        self.assertEqual(body.get_attribute("data-theme"), "light")
        
        # Toggle back to dark theme
        theme_btn.click()
        self.assertEqual(body.get_attribute("data-theme"), "dark")
        
        self.log("-> SUCCESS: Theme switcher toggled successfully.")
        self._test_has_failed = False
        self.logout()

    def test_06_query_execution_and_standard_caching(self):
        self.log("[Test 06] Testing query compilation, data table rendering, and standard cache hits...")
        self.login("admin", ADMIN_PASSWORD)
        
        # Wait for connection
        WebDriverWait(self.driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        
        # Submit query
        input_box = WebDriverWait(self.driver, 10).until(
            EC.element_to_be_clickable((By.ID, "user-input"))
        )
        self.driver.execute_script("arguments[0].focus();", input_box)
        time.sleep(0.5)
        input_box.clear()
        query_text = "How many patients do we have in total?"
        input_box.send_keys(query_text)
        time.sleep(0.5)
        
        send_btn = WebDriverWait(self.driver, 5).until(
            EC.element_to_be_clickable((By.ID, "send-button"))
        )
        send_btn.click()
        
        # Wait for result card to render (loader disappears)
        time.sleep(8)
        
        # Check table result is present
        result_table = WebDriverWait(self.driver, 45).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "result-table"))
        )
        self.assertTrue(result_table.is_displayed())
        
        # Resubmit query to verify cached hit
        input_box = WebDriverWait(self.driver, 10).until(
            EC.element_to_be_clickable((By.ID, "user-input"))
        )
        self.driver.execute_script("arguments[0].focus();", input_box)
        time.sleep(0.5)
        input_box.clear()
        input_box.send_keys(query_text)
        time.sleep(0.5)
        
        send_btn = WebDriverWait(self.driver, 5).until(
            EC.element_to_be_clickable((By.ID, "send-button"))
        )
        send_btn.click()
        
        # Wait a bit more for cache hit to settle
        time.sleep(5)
        
        # Find cache badge in last response card
        cache_badges = self.driver.find_elements(By.CLASS_NAME, "cache-badge")
        self.assertGreater(len(cache_badges), 0)
        self.log("-> SUCCESS: Query output rendered in HTML table and standard cache badge verified.")
        self._test_has_failed = False
        self.logout()

    def test_07_query_lineage(self):
        self.log("[Test 07] Testing lineage audit logs visual tree extraction...")
        self.login("admin", ADMIN_PASSWORD)
        
        # Submit query involving a join
        WebDriverWait(self.driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        input_box = WebDriverWait(self.driver, 10).until(
            EC.element_to_be_clickable((By.ID, "user-input"))
        )
        self.driver.execute_script("arguments[0].focus();", input_box)
        time.sleep(0.5)
        input_box.clear()
        input_box.send_keys("What is the count of providers in each department? Show top 5.")
        time.sleep(0.5)
        
        send_btn = WebDriverWait(self.driver, 5).until(
            EC.element_to_be_clickable((By.ID, "send-button"))
        )
        send_btn.click()
        
        time.sleep(8)
        
        # Click view lineage details
        lineage_summary = WebDriverWait(self.driver, 45).until(
            EC.element_to_be_clickable((By.CLASS_NAME, "lineage-summary"))
        )
        lineage_summary.click()
        
        # Verify lineage badges
        table_nodes = self.driver.find_elements(By.CLASS_NAME, "table-node")
        self.assertGreater(len(table_nodes), 0)
        self.log("-> SUCCESS: Query lineage source tables and Badge projections verified.")
        self._test_has_failed = False
        self.logout()

    def test_08_expert_override_loop(self):
        self.log("[Test 08] Testing RLHF expert overrides & 'Expert Approved' status...")
        self.login("admin", ADMIN_PASSWORD)
        
        WebDriverWait(self.driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        
        query_text = "Count the patients in the database"
        input_box = WebDriverWait(self.driver, 10).until(
            EC.element_to_be_clickable((By.ID, "user-input"))
        )
        self.driver.execute_script("arguments[0].focus();", input_box)
        time.sleep(0.5)
        input_box.clear()
        input_box.send_keys(query_text)
        time.sleep(0.5)
        
        send_btn = WebDriverWait(self.driver, 5).until(
            EC.element_to_be_clickable((By.ID, "send-button"))
        )
        send_btn.click()
        
        time.sleep(8)
        
        # Open suggest override form
        override_summary = WebDriverWait(self.driver, 45).until(
            EC.element_to_be_clickable((By.CLASS_NAME, "override-summary"))
        )
        override_summary.click()
        
        # Edit SQL text area
        textarea = self.driver.find_element(By.CLASS_NAME, "override-textarea")
        sql_text = textarea.get_attribute("value")
        textarea.clear()
        textarea.send_keys(sql_text + " -- expert validation")
        
        # Save correction
        self.driver.find_element(By.CLASS_NAME, "submit-override-btn").click()
        
        # Wait for status message
        status_msg = WebDriverWait(self.driver, 5).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "override-status-msg"))
        )
        WebDriverWait(self.driver, 5).until(
            EC.text_to_be_present_in_element((By.CLASS_NAME, "override-status-msg"), "Override saved successfully")
        )
        
        # Submit the same query again
        input_box = WebDriverWait(self.driver, 10).until(
            EC.element_to_be_clickable((By.ID, "user-input"))
        )
        self.driver.execute_script("arguments[0].focus();", input_box)
        time.sleep(0.5)
        input_box.clear()
        input_box.send_keys(query_text)
        time.sleep(0.5)
        
        send_btn = WebDriverWait(self.driver, 5).until(
            EC.element_to_be_clickable((By.ID, "send-button"))
        )
        send_btn.click()
        
        # Check expert approved badge in result (wait up to 15 seconds for LLM response)
        expert_badge = WebDriverWait(self.driver, 15).until(
            EC.presence_of_element_located((By.CLASS_NAME, "expert-badge"))
        )
        self.assertTrue(expert_badge.is_displayed())
        self.log("-> SUCCESS: SQL override loop registered and 'Expert Approved' badge displayed on reload.")
        self._test_has_failed = False
        self.logout()

    def test_09_compliance_pii_masking_researcher(self):
        self.log("[Test 09] Testing HIPAA compliance and PII masking for Researcher role...")
        self.login("researcher", RESEARCHER_PASSWORD)
        
        WebDriverWait(self.driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        
        # Query that returns patient name details
        input_box = WebDriverWait(self.driver, 10).until(
            EC.element_to_be_clickable((By.ID, "user-input"))
        )
        self.driver.execute_script("arguments[0].focus();", input_box)
        time.sleep(0.5)
        input_box.clear()
        input_box.send_keys("Give me the details of patients")
        time.sleep(0.5)
        
        send_btn = WebDriverWait(self.driver, 5).until(
            EC.element_to_be_clickable((By.ID, "send-button"))
        )
        send_btn.click()
        
        time.sleep(8)
        
        # Inspect table rows for masked lock icons
        result_table = WebDriverWait(self.driver, 45).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "result-table"))
        )
        
        # Check for lock icons or masked characters
        lock_icons = result_table.find_elements(By.CLASS_NAME, "fa-lock")
        self.assertGreater(len(lock_icons), 0)
        self.log(f"-> SUCCESS: HIPAA Dynamic RBAC masking verified. Found {len(lock_icons)} PII lock/masked cells.")
        self._test_has_failed = False
        self.logout()

    def test_10_semantic_configurator_admin(self):
        self.log("[Test 10] Testing Semantic Configurator Panel for Admin and RBAC visibility...")
        driver = self.driver
        
        # 1. Log in as researcher first and verify Settings button is NOT displayed
        self.login("researcher", RESEARCHER_PASSWORD)
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        settings_btn = driver.find_element(By.ID, "settings-toggle-btn")
        self.assertFalse(settings_btn.is_displayed(), "Settings button should be hidden for Researcher role.")
        self.log("-> SUCCESS: Verified settings button is hidden for non-admin user.")
        self.logout()
        
        # 2. Log in as admin and verify Settings button IS displayed
        self.login("admin", ADMIN_PASSWORD)
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        settings_btn = WebDriverWait(driver, 5).until(
            EC.visibility_of_element_located((By.ID, "settings-toggle-btn"))
        )
        self.assertTrue(settings_btn.is_displayed(), "Settings button should be visible for Admin role.")
        
        # 3. Click Settings to open drawer
        settings_btn.click()
        overlay = WebDriverWait(driver, 5).until(
            EC.visibility_of_element_located((By.ID, "settings-overlay"))
        )
        self.assertTrue(overlay.is_displayed(), "Settings drawer overlay should be visible after click.")
        self.log("-> SUCCESS: Opened Semantic Configurator drawer.")

        # Test Auto-Discover button on default Entities tab
        discover_btn = driver.find_element(By.ID, "discover-schema-btn")
        discover_btn.click()
        time.sleep(1)
        alert = driver.switch_to.alert
        alert.accept()
        time.sleep(2)
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "settings-status-msg"), "discovered successfully")
        )
        self.log("-> SUCCESS: Verified Auto-Discover schema mapping.")
        
        # 4. Navigate to Metrics tab and verify content
        metrics_tab_btn = driver.find_element(By.XPATH, "//button[@data-tab='tab-metrics']")
        metrics_tab_btn.click()
        time.sleep(1)
        
        # Check initial metric cards are visible
        metric_cards = driver.find_elements(By.CLASS_NAME, "metric-card")
        self.assertGreater(len(metric_cards), 0)
        self.log(f"-> Verified {len(metric_cards)} metric cards are rendered.")
        
        # 5. Click Add Metric
        add_metric_btn = driver.find_element(By.ID, "add-metric-btn")
        add_metric_btn.click()
        time.sleep(1)
        
        # Verify a new card is added
        new_metric_cards = driver.find_elements(By.CLASS_NAME, "metric-card")
        self.assertEqual(len(new_metric_cards), len(metric_cards) + 1, "A new metric card should be appended.")
        
        # 6. Fill in the newly added card (last card)
        last_card = new_metric_cards[-1]
        name_input = last_card.find_element(By.CLASS_NAME, "metric-name")
        formula_textarea = last_card.find_element(By.CLASS_NAME, "metric-formula")
        desc_input = last_card.find_element(By.CLASS_NAME, "metric-description")
        
        name_input.send_keys("Selenium Dynamic Metric")
        formula_textarea.send_keys("SELECT COUNT(*) FROM vitals")
        desc_input.send_keys("Metric compiled by Selenium E2E test suite")

        # Test Formula validation check in UI
        test_formula_btn = last_card.find_element(By.CLASS_NAME, "test-metric-btn")
        test_formula_btn.click()
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.XPATH, "(//span[contains(@class, 'test-feedback-msg')])[last()]"), "Valid!")
        )
        self.log("-> SUCCESS: Verified metric SQL dry-run compiler check from UI.")
        
        # 7. Save and Hot-Reload
        save_btn = driver.find_element(By.ID, "save-settings-btn")
        save_btn.click()
        
        # Wait for status message indicating success
        status_msg = WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.ID, "settings-status-msg"))
        )
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "settings-status-msg"), "saved & hot-reloaded")
        )
        self.log("-> SUCCESS: Semantic config changes saved and hot-reloaded successfully.")
        
        # 8. Close drawer
        close_btn = driver.find_element(By.ID, "close-settings-btn")
        close_btn.click()
        
        # Wait for drawer to close
        WebDriverWait(driver, 5).until(
            EC.invisibility_of_element_located((By.ID, "settings-overlay"))
        )
        self.log("-> SUCCESS: Closed configurator drawer.")
        self._test_has_failed = False
        self.logout()

    def test_11_semantic_configurator_import(self):
        self.log("[Test 11] Testing Configurator Import JSON configuration and validation...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        
        # 1. Open drawer
        settings_btn = WebDriverWait(driver, 5).until(
            EC.visibility_of_element_located((By.ID, "settings-toggle-btn"))
        )
        settings_btn.click()
        WebDriverWait(driver, 5).until(
            EC.visibility_of_element_located((By.ID, "settings-overlay"))
        )
        # Wait for initial async /api/config load to finish before importing
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CLASS_NAME, "entity-card"))
        )
        self.log("-> SUCCESS: Opened Semantic Configurator drawer.")
        
        # 2. Write a temporary config JSON file for testing import
        import json
        temp_config = {
            "version": "1.0.0",
            "entities": {
                "ImportedPatient": {
                    "table_name": "patients",
                    "primary_key": "patient_id",
                    "description": "Imported Patient demographic entity",
                    "fields": {
                        "patientId": "patient_id",
                        "fullName": {
                            "column_name": "full_name",
                            "classification": "pii_name"
                        }
                    }
                }
            },
            "relationships": [],
            "metrics": {
                "Imported Patient Count": {
                    "description": "Total count of patients imported",
                    "formula": "SELECT COUNT(*) FROM patients"
                }
            },
            "security_policies": {
                "roles": {
                    "researcher": {
                        "masking_rules": {
                            "pii_name": "mask_name"
                        },
                        "abac_policies": []
                    }
                }
            }
        }
        
        BASE_DIR = os.path.dirname(os.path.abspath(__file__))
        temp_file_path = os.path.abspath(os.path.join(BASE_DIR, "temp_import_config.json"))
        with open(temp_file_path, "w", encoding="utf-8") as f:
            json.dump(temp_config, f, indent=2)
            
        try:
            # 3. Simulate file upload using the hidden file input
            file_input = driver.find_element(By.ID, "import-config-file")
            file_input.send_keys(temp_file_path)
            
            # 4. Wait for import success message in status
            WebDriverWait(driver, 10).until(
                EC.text_to_be_present_in_element((By.ID, "settings-status-msg"), "imported successfully")
            )
            self.log("-> SUCCESS: Uploaded configuration file and verified success status.")
            
            # 5. Check if the newly imported metric card is loaded
            # Switch to Predefined Metrics tab
            metrics_tab_btn = driver.find_element(By.XPATH, "//button[@data-tab='tab-metrics']")
            metrics_tab_btn.click()
            time.sleep(1)
            
            # Verify the Imported Patient Count card is visible
            metric_cards = driver.find_elements(By.CLASS_NAME, "metric-card")
            imported_card_found = False
            for card in metric_cards:
                name_input = card.find_element(By.CLASS_NAME, "metric-name")
                if name_input.get_attribute("value") == "Imported Patient Count":
                    imported_card_found = True
                    break
            self.assertTrue(imported_card_found, "The imported metric card 'Imported Patient Count' should be displayed.")
            self.log("-> SUCCESS: Verified the imported metric card exists in the Predefined Metrics tab.")
            
            # 6. Click Save & Hot-Reload to verify save works
            save_btn = driver.find_element(By.ID, "save-settings-btn")
            save_btn.click()
            
            WebDriverWait(driver, 10).until(
                EC.text_to_be_present_in_element((By.ID, "settings-status-msg"), "saved & hot-reloaded")
            )
            self.log("-> SUCCESS: Imported changes saved and hot-reloaded successfully.")
            
            # 7. Close drawer
            close_btn = driver.find_element(By.ID, "close-settings-btn")
            close_btn.click()
            
            WebDriverWait(driver, 5).until(
                EC.invisibility_of_element_located((By.ID, "settings-overlay"))
            )
            self.log("-> SUCCESS: Closed configurator drawer after import.")
            
        finally:
            # Clean up the temp import file
            if os.path.exists(temp_file_path):
                os.remove(temp_file_path)
                
        self._test_has_failed = False
        self.logout()

    def test_12_audit_ledger_flow_and_chain_verification(self):
        self.log("[Test 12] Testing Immutable Audit Ledger logging and chain validation...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)
        
        # Wait for connected
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        
        # 1. Run a query to generate an audit log record
        input_box = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "user-input"))
        )
        self.driver.execute_script("arguments[0].focus();", input_box)
        time.sleep(0.5)
        input_box.clear()
        query_text = "How many patients do we have in total?"
        input_box.send_keys(query_text)
        time.sleep(0.5)
        
        send_btn = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.ID, "send-button"))
        )
        send_btn.click()
        
        # Wait for the results to finish rendering (standard time is up to 8s)
        time.sleep(8)
        
        # Verify table result is present
        result_table = WebDriverWait(driver, 45).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "result-table"))
        )
        self.assertTrue(result_table.is_displayed())
        self.log("-> Query successfully executed.")
        
        # 2. Open Configurators settings drawer
        settings_btn = WebDriverWait(driver, 5).until(
            EC.visibility_of_element_located((By.ID, "settings-toggle-btn"))
        )
        settings_btn.click()
        
        # Wait for drawer overlay to display
        WebDriverWait(driver, 5).until(
            EC.visibility_of_element_located((By.ID, "settings-overlay"))
        )
        self.log("-> Configurator settings drawer opened.")
        
        # 3. Switch to Audit Logs tab
        audit_tab_btn = driver.find_element(By.XPATH, "//button[@data-tab='tab-audit-logs']")
        audit_tab_btn.click()
        time.sleep(1)
        
        # 4. Verify log entry exists in table
        tbody = WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.ID, "audit-logs-tbody"))
        )
        
        rows = tbody.find_elements(By.TAG_NAME, "tr")
        self.assertGreater(len(rows), 0, "Audit logs table should contain at least one logged row.")
        
        # Check first row contains query details
        first_row_text = rows[0].text
        self.assertIn("admin", first_row_text)
        self.assertIn("patients", first_row_text.lower())
        self.log("-> Verified query transaction logged inside Audit Ledger table.")
        
        # 5. Click Verify Ledger Chain button
        verify_btn = driver.find_element(By.ID, "verify-audit-chain-btn")
        verify_btn.click()
        
        # 6. Assert validation success message
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "settings-status-msg"), "integrity verified successfully")
        )
        self.log("-> SUCCESS: Cryptographic ledger chain validation successfully verified.")
        
        # 7. Close drawer
        close_btn = driver.find_element(By.ID, "close-settings-btn")
        close_btn.click()
        
        WebDriverWait(driver, 5).until(
            EC.invisibility_of_element_located((By.ID, "settings-overlay"))
        )
        
        self._test_has_failed = False
        self.logout()

    def test_13_dynamic_few_shot_and_vector_rag_details_panel(self):
        self.log("[Test 13] Testing Dynamic Few-Shot RAG matches and Table Reflection badge rendering in UI...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)
        
        # Wait for connected
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        
        # Submit clinical query that triggers few-shot matching and schema reflection
        input_box = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "user-input"))
        )
        self.driver.execute_script("arguments[0].focus();", input_box)
        time.sleep(0.5)
        input_box.clear()
        input_box.send_keys("Find all patients who have active allergies")
        time.sleep(0.5)
        
        send_btn = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.ID, "send-button"))
        )
        send_btn.click()
        
        # Wait for results to render (FastAPI and LLM processing)
        time.sleep(8)
        
        # Verify result table is shown
        result_table = WebDriverWait(driver, 45).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "result-table"))
        )
        self.assertTrue(result_table.is_displayed())
        
        # Click the collapsible 'Token & Latency Details' summary element
        token_details_summary = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, ".token-details summary"))
        )
        # Scroll summary into view and click
        driver.execute_script("arguments[0].scrollIntoView(true);", token_details_summary)
        time.sleep(1)
        token_details_summary.click()
        time.sleep(1)
        
        # Verify RAG table badges are rendered
        rag_table_badges = driver.find_elements(By.CLASS_NAME, "rag-table-badge")
        self.assertGreater(len(rag_table_badges), 0, "At least one RAG table badge should be displayed.")
        
        # Verify retrieved few-shot example cards are rendered
        few_shot_cards = driver.find_elements(By.CLASS_NAME, "few-shot-example-card")
        self.assertGreater(len(few_shot_cards), 0, "Retrieved few-shot example cards should be displayed.")
        
        first_card_text = few_shot_cards[0].text
        self.assertIn("allergies", first_card_text.lower())
        self.log("-> SUCCESS: Dynamic few-shot examples and RAG table badges verified successfully in UI details panel.")
        
        self._test_has_failed = False
        self.logout()

    def test_14_bypass_groups_saving(self):
        self.log("[Test 14] Testing saving bypass groups toggles inside settings configurator...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)
        
        # Open drawer
        settings_btn = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.ID, "settings-toggle-btn"))
        )
        settings_btn.click()
        
        # Wait for drawer overlay to display
        WebDriverWait(driver, 5).until(
            EC.visibility_of_element_located((By.ID, "settings-overlay"))
        )
        
        # Click the "Bypass Groups" tab
        groups_tab_btn = driver.find_element(By.XPATH, "//button[@data-tab='tab-groups']")
        groups_tab_btn.click()
        time.sleep(1)
        
        # Find checkbox for doctor (we can locate by value="doctor")
        doctor_checkbox = driver.find_element(By.XPATH, "//input[@class='group-bypass-checkbox'][@value='doctor']")
        
        # Toggle it via JS click since it is a stylized toggle switch with opacity 0
        driver.execute_script("arguments[0].click();", doctor_checkbox)
        time.sleep(0.5)
        
        # Let's verify it is checked
        self.assertTrue(doctor_checkbox.is_selected())
        
        # Click save
        save_btn = driver.find_element(By.ID, "save-settings-btn")
        save_btn.click()
        
        # Wait for settings status success
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "settings-status-msg"), "saved & hot-reloaded")
        )
        self.log("-> Configurator settings saved successfully.")
        
        # Close settings drawer
        close_btn = driver.find_element(By.ID, "close-settings-btn")
        close_btn.click()
        WebDriverWait(driver, 5).until(
            EC.invisibility_of_element_located((By.ID, "settings-overlay"))
        )
        
        # Reopen settings drawer to verify persistence
        settings_btn = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.ID, "settings-toggle-btn"))
        )
        settings_btn.click()
        WebDriverWait(driver, 5).until(
            EC.visibility_of_element_located((By.ID, "settings-overlay"))
        )
        
        # Click tab
        groups_tab_btn = driver.find_element(By.XPATH, "//button[@data-tab='tab-groups']")
        groups_tab_btn.click()
        time.sleep(1)
        
        # Assert doctor checkbox is still selected
        doctor_checkbox = driver.find_element(By.XPATH, "//input[@class='group-bypass-checkbox'][@value='doctor']")
        self.assertTrue(doctor_checkbox.is_selected())
        self.log("-> SUCCESS: Bypass group configurations saved and verified persistent.")
        
        # Save screenshot of Bypass Groups tab
        try:
            screenshots_dir = os.path.abspath(os.path.join(BASE_DIR, "..", "screenshots"))
            os.makedirs(screenshots_dir, exist_ok=True)
            screenshot_path = os.path.join(screenshots_dir, "12_Bypass_Groups_Configurator_Tab.png")
            driver.save_screenshot(screenshot_path)
            self.log(f"-> Captured Bypass Groups tab screenshot: {screenshot_path}")
        except Exception as e:
            self.log(f"-> Failed to capture Bypass Groups tab screenshot: {e}")
            
        self._test_has_failed = False
        self.logout()

    def test_15_query_cost_bypass(self):
        self.log("[Test 15] Testing query cost blocks for normal users and bypass for approved groups...")
        driver = self.driver
        
        # 1. Log in as researcher (role not bypassed by default)
        self.login("researcher", RESEARCHER_PASSWORD)
        
        # Wait for connected
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        
        # Submit a query that scans the large encounters table
        input_box = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "user-input"))
        )
        self.driver.execute_script("arguments[0].focus();", input_box)
        time.sleep(0.5)
        self.driver.execute_script("arguments[0].value = 'Show all records from encounters'; arguments[0].dispatchEvent(new Event('input'));", input_box)
        time.sleep(0.5)
        
        send_btn = driver.find_element(By.ID, "send-button")
        self.driver.execute_script("arguments[0].click();", send_btn)
        
        # Wait for failure response
        time.sleep(6)
        
        error_bubble = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CLASS_NAME, "error-bubble"))
        )
        self.assertIn("Cost violation", error_bubble.text)
        self.log("-> SUCCESS: Query correctly blocked with cost safety violation for researcher.")
        try:
            screenshots_dir = os.path.abspath(os.path.join(BASE_DIR, "..", "screenshots"))
            os.makedirs(screenshots_dir, exist_ok=True)
            self.driver.save_screenshot(os.path.join(screenshots_dir, "13_Cost_Safety_Blocked_Query.png"))
            self.log("-> Captured Cost Safety Blocked Query screenshot.")
        except Exception as e:
            self.log(f"-> Failed to capture Blocked Query screenshot: {e}")
        self.logout()
        
        # 2. Log in as admin to add doctor to HighPerformanceQueryGroup
        self.login("admin", ADMIN_PASSWORD)
        
        settings_btn = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.ID, "settings-toggle-btn"))
        )
        settings_btn.click()
        WebDriverWait(driver, 5).until(
            EC.visibility_of_element_located((By.ID, "settings-overlay"))
        )
        
        groups_tab_btn = driver.find_element(By.XPATH, "//button[@data-tab='tab-groups']")
        groups_tab_btn.click()
        time.sleep(1)
        
        doctor_checkbox = driver.find_element(By.XPATH, "//input[@class='group-bypass-checkbox'][@value='doctor']")
        if not doctor_checkbox.is_selected():
            driver.execute_script("arguments[0].click();", doctor_checkbox)
            time.sleep(0.5)
            
        save_btn = driver.find_element(By.ID, "save-settings-btn")
        save_btn.click()
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "settings-status-msg"), "saved & hot-reloaded")
        )
        self.log("-> Doctor added to HighPerformanceQueryGroup and settings saved.")
        self.logout()
        
        # 3. Log in as doctor (now bypassed)
        self.login("doctor", DOCTOR_PASSWORD)
        
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        
        input_box = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "user-input"))
        )
        self.driver.execute_script("arguments[0].focus();", input_box)
        time.sleep(0.5)
        self.driver.execute_script("arguments[0].value = 'Show all records from encounters'; arguments[0].dispatchEvent(new Event('input'));", input_box)
        time.sleep(0.5)
        
        send_btn = driver.find_element(By.ID, "send-button")
        self.driver.execute_script("arguments[0].click();", send_btn)
        
        # Doctor bypasses cost safety and query should succeed
        time.sleep(10)
        
        result_table = WebDriverWait(driver, 45).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "result-table"))
        )
        self.assertTrue(result_table.is_displayed())
        self.log("-> SUCCESS: Doctor bypassed cost safety check and successfully executed heavy query.")
        try:
            screenshots_dir = os.path.abspath(os.path.join(BASE_DIR, "..", "screenshots"))
            os.makedirs(screenshots_dir, exist_ok=True)
            self.driver.save_screenshot(os.path.join(screenshots_dir, "14_Cost_Safety_Bypass_Success.png"))
            self.log("-> Captured Cost Safety Bypass Success screenshot.")
        except Exception as e:
            self.log(f"-> Failed to capture Bypass Success screenshot: {e}")
        
        self._test_has_failed = False
        self.logout()

    def test_16_gitops_pr_sync(self):
        self.log("[Test 16] Testing GitOps Pull Request synchronization tab and form...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)
        
        # Wait for connected
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        
        # 1. Open settings configurator drawer
        settings_btn = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.ID, "settings-toggle-btn"))
        )
        settings_btn.click()
        WebDriverWait(driver, 5).until(
            EC.visibility_of_element_located((By.ID, "settings-overlay"))
        )
        
        # 2. Click the new "GitOps PR Sync" tab button (scroll into view in case tab bar overflows)
        gitops_tab_btn = driver.find_element(By.XPATH, "//button[@data-tab='tab-gitops']")
        driver.execute_script("arguments[0].scrollIntoView({block: 'nearest', inline: 'center'}); arguments[0].click();", gitops_tab_btn)
        time.sleep(1.5) # Wait for active branch and target dropdown to load
        
        # 3. Assert active branch input is loaded and populated
        active_branch_input = driver.find_element(By.ID, "gitops-active-branch")
        active_branch = active_branch_input.get_attribute("value")
        self.assertIsNotNone(active_branch)
        self.assertNotEqual(active_branch, "")
        self.assertNotEqual(active_branch, "Loading...")
        self.log(f"-> Active branch verified: '{active_branch}'")
        
        # 4. Check if dropdown is populated
        target_select = driver.find_element(By.ID, "gitops-target-branch")
        options = target_select.find_elements(By.TAG_NAME, "option")
        # There should be at least the placeholder option
        self.assertGreater(len(options), 0)
        
        # 5. Capture a screenshot of the GitOps PR Sync panel
        try:
            screenshots_dir = os.path.abspath(os.path.join(BASE_DIR, "..", "screenshots"))
            os.makedirs(screenshots_dir, exist_ok=True)
            screenshot_path = os.path.join(screenshots_dir, "15_GitOps_PR_Sync_Tab.png")
            driver.save_screenshot(screenshot_path)
            self.log(f"-> Captured GitOps tab screenshot: {screenshot_path}")
        except Exception as e:
            self.log(f"-> Failed to capture GitOps tab screenshot: {e}")
            
        # 6. Close drawer
        close_btn = driver.find_element(By.ID, "close-settings-btn")
        close_btn.click()
        WebDriverWait(driver, 5).until(
            EC.invisibility_of_element_located((By.ID, "settings-overlay"))
        )
        
        self._test_has_failed = False
        self.logout()

    def test_17_federated_query_router(self):
        self.log("[Test 17] Testing Federated Query Virtualization Engine...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)
        
        # Wait for connected
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        
        # Submit federated query
        input_box = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "user-input"))
        )
        self.driver.execute_script("arguments[0].focus();", input_box)
        time.sleep(0.5)
        
        federated_query = (
            "SELECT p.full_name, d.department_name, e.total_charges "
            "FROM patients p "
            "JOIN encounters e ON p.patient_id = e.patient_id "
            "JOIN departments d ON e.department_id = d.department_id "
            "ORDER BY e.total_charges DESC LIMIT 5"
        )
        self.driver.execute_script(f"arguments[0].value = {repr(federated_query)}; arguments[0].dispatchEvent(new Event('input'));", input_box)
        time.sleep(0.5)
        
        send_btn = driver.find_element(By.ID, "send-button")
        self.driver.execute_script("arguments[0].click();", send_btn)
        
        # Wait for result (FastAPI / query decomposition / in-memory join)
        time.sleep(10)
        
        # Verify table is rendered
        result_table = WebDriverWait(driver, 45).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "result-table"))
        )
        self.assertTrue(result_table.is_displayed())
        
        # Verify that uvicorn logs contain the federated engine logs
        results_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "results"))
        uvicorn_log_path = os.path.join(results_dir, "uvicorn.log")
        dev_uvicorn_log_path = os.path.abspath(os.path.join(BASE_DIR, "..", "backend", "uvicorn.log"))
        
        # Flush backend uvicorn.log buffer if any, or wait for file write
        time.sleep(2)
        
        logs = ""
        if os.path.exists(uvicorn_log_path):
            with open(uvicorn_log_path, "r", encoding="utf-8") as f:
                logs += f.read()
        if os.path.exists(dev_uvicorn_log_path):
            with open(dev_uvicorn_log_path, "r", encoding="utf-8") as f:
                logs += f.read()
            
        # Check if the backend uvicorn subprocess failed to bind due to a port conflict
        is_port_conflict = "10048" in logs or "address already in use" in logs.lower()
        if not is_port_conflict:
            self.assertIn("-> Running Federated Join across local SQLite and remote Databricks...", logs)
            self.log("-> SUCCESS: Verified federated query engine execution in uvicorn console logs.")
        else:
            self.log("-> Bypassing log file validation since the backend subprocess encountered a port conflict (running against pre-existing dev server).")
        
        # Verify result contains actual joined departments and patients
        table_text = result_table.text
        self.assertIn("Saanvi Das", table_text)
        self.assertIn("Diabetology", table_text)
        self.log("-> SUCCESS: Verified table outputs containing unified clinical / department mappings.")
        
        # Save screenshot of Federated Query Router result page
        try:
            screenshots_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "screenshots"))
            os.makedirs(screenshots_dir, exist_ok=True)
            screenshot_path = os.path.join(screenshots_dir, "16_Federated_Query_Router.png")
            driver.save_screenshot(screenshot_path)
            self.log(f"-> Captured Federated Query Router screenshot: {screenshot_path}")
        except Exception as e:
            self.log(f"-> Failed to capture Federated Query Router screenshot: {e}")
            
        self._test_has_failed = False
        self.logout()

    def test_18_query_result_visual_charting(self):
        self.log("[Test 18] Testing dynamic visual charting modal and axis select mapping controls...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)
        
        # Wait for connected
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        
        # Submit query that yields numeric results (active allergies by severity)
        input_box = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "user-input"))
        )
        self.driver.execute_script("arguments[0].focus();", input_box)
        time.sleep(0.5)
        
        query = "What is the count of active allergies grouped by severity?"
        self.driver.execute_script(f"arguments[0].value = {repr(query)}; arguments[0].dispatchEvent(new Event('input'));", input_box)
        time.sleep(0.5)
        
        send_btn = driver.find_element(By.ID, "send-button")
        self.driver.execute_script("arguments[0].click();", send_btn)
        
        # Wait for results to compile and display
        time.sleep(8)
        
        # Verify result table is rendered
        result_table = WebDriverWait(driver, 45).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "result-table"))
        )
        self.assertTrue(result_table.is_displayed())
        
        # Verify "Visualize Results" button is visible inside query-meta-bar
        visualize_btn = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CLASS_NAME, "visualize-results-btn"))
        )
        self.assertTrue(visualize_btn.is_displayed())
        
        # Click the Visualize button to open the Chart Modal
        visualize_btn.click()
        time.sleep(1.5)
        
        # Verify chart overlay is displayed
        chart_overlay = driver.find_element(By.ID, "chart-overlay")
        self.assertTrue(chart_overlay.is_displayed(), "Chart modal overlay should be visible.")
        
        # Check if select controls are loaded and populated
        chart_type_select = driver.find_element(By.ID, "chart-type-select")
        chart_x_select = driver.find_element(By.ID, "chart-x-select")
        chart_y_select = driver.find_element(By.ID, "chart-y-select")
        
        self.assertGreater(len(chart_type_select.find_elements(By.TAG_NAME, "option")), 0)
        self.assertGreater(len(chart_x_select.find_elements(By.TAG_NAME, "option")), 0)
        self.assertGreater(len(chart_y_select.find_elements(By.TAG_NAME, "option")), 0)
        self.log("-> Select dropdown options loaded and axis values populated successfully.")
        
        # Capture a screenshot of the visual charting modal
        try:
            screenshots_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "screenshots"))
            os.makedirs(screenshots_dir, exist_ok=True)
            screenshot_path = os.path.join(screenshots_dir, "17_Visual_Charting_Modal.png")
            driver.save_screenshot(screenshot_path)
            self.log(f"-> Captured Visual Charting modal screenshot: {screenshot_path}")
        except Exception as e:
            self.log(f"-> Failed to capture charting screenshot: {e}")
            
        # Close the chart modal
        close_btn = driver.find_element(By.ID, "close-chart-btn")
        close_btn.click()
        time.sleep(1)
        self.assertFalse(chart_overlay.is_displayed(), "Chart overlay should be hidden after closing.")
        self.log("-> SUCCESS: Dynamic visual charting modal verified and dismissed.")
        
        self._test_has_failed = False
        self.logout()

    def test_19_sidebar_search_and_date_grouping(self):
        self.log("[Test 19] Testing sidebar session search and date-based grouping...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)
        
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        
        # 1. Inject custom chat sessions into localStorage
        driver.execute_script("""
            localStorage.setItem('chat_sessions', JSON.stringify([
                {threadId: 't1', title: 'Searchable Today Query', timestamp: new Date().toLocaleString()},
                {threadId: 't2', title: 'Another Today Query', timestamp: new Date().toLocaleString()},
                {threadId: 't3', title: 'Yesterday Query', timestamp: new Date(Date.now() - 86400000).toLocaleString()},
                {threadId: 't4', title: 'Older Query', timestamp: new Date(Date.now() - 3*86400000).toLocaleString()}
            ]));
            window.loadChatSessions();
        """)
        time.sleep(1)
        
        # 2. Verify history group headers are visible and contain grouping names
        group_headers = driver.find_elements(By.CLASS_NAME, "history-group-header")
        self.assertGreater(len(group_headers), 0)
        group_texts = [g.text.strip() for g in group_headers]
        self.assertIn("TODAY", group_texts)
        self.assertIn("YESTERDAY", group_texts)
        self.assertIn("OLDER", group_texts)
        self.log("-> Group headers verified: " + str(group_texts))
        
        # 3. Verify total session count
        items = driver.find_elements(By.CLASS_NAME, "history-item")
        titles = [item.find_element(By.CLASS_NAME, "session-title").text for item in items if item.find_elements(By.CLASS_NAME, "session-title")]
        self.assertEqual(len(titles), 4)
        
        # 4. Perform search filtering
        search_input = driver.find_element(By.ID, "history-search-input")
        search_input.clear()
        search_input.send_keys("Searchable")
        time.sleep(1)
        
        items = driver.find_elements(By.CLASS_NAME, "history-item")
        filtered_titles = [item.find_element(By.CLASS_NAME, "session-title").text for item in items if item.find_elements(By.CLASS_NAME, "session-title")]
        self.assertEqual(len(filtered_titles), 1)
        self.assertEqual(filtered_titles[0], "Searchable Today Query")
        self.log("-> Search filtering verified successfully with query 'Searchable'.")
        
        # 5. Clear search input and search for another query
        search_input.clear()
        search_input.send_keys("Yesterday")
        time.sleep(1)
        
        items = driver.find_elements(By.CLASS_NAME, "history-item")
        filtered_titles = [item.find_element(By.CLASS_NAME, "session-title").text for item in items if item.find_elements(By.CLASS_NAME, "session-title")]
        self.assertEqual(len(filtered_titles), 1)
        self.assertEqual(filtered_titles[0], "Yesterday Query")
        self.log("-> Search filtering verified successfully with query 'Yesterday'.")
        
        # Capture a screenshot
        try:
            screenshots_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "screenshots"))
            os.makedirs(screenshots_dir, exist_ok=True)
            screenshot_path = os.path.join(screenshots_dir, "18_Sidebar_Search_Filtered.png")
            driver.save_screenshot(screenshot_path)
            self.log(f"-> Captured sidebar search screenshot: {screenshot_path}")
        except Exception as e:
            self.log(f"-> Failed to capture search screenshot: {e}")
            
        self._test_has_failed = False
        self.logout()

    def test_20_csv_dataset_export(self):
        self.log("[Test 20] Testing client-side CSV dataset export...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)
        
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        
        # 1. Mock window anchor click to capture CSV text download
        driver.execute_script("""
            window.__downloaded_csv_data = null;
            const originalClick = HTMLAnchorElement.prototype.click;
            HTMLAnchorElement.prototype.click = function() {
                if (this.download.startsWith("query_export_") || this.href.startsWith("blob:")) {
                    fetch(this.href)
                        .then(r => r.text())
                        .then(text => { window.__downloaded_csv_data = text; });
                }
                originalClick.apply(this, arguments);
            };
        """)
        
        # 2. Append mock assistant response with dataset details
        driver.execute_script("""
            appendAssistantResponse(
                "SELECT name, age FROM patients",
                [["*** (Protected Name, Lock)", 12], ["John Doe", 45]],
                {"input": 10, "output": 10, "total": 20},
                false,
                "List of patient details",
                120.5,
                {},
                "gpt-4o-mini",
                0,
                false,
                {},
                0.0,
                "Show patient name and age",
                [],
                0.0,
                [],
                [],
                [],
                ""
            );
        """)
        time.sleep(1)
        
        # 3. Verify export button is present
        export_btn = WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "export-csv-btn"))
        )
        self.assertTrue(export_btn.is_displayed())
        
        # 4. Click the CSV export button
        export_btn.click()
        
        # 5. Wait for the captured CSV data and assert its values
        csv_data = WebDriverWait(driver, 5).until(
            lambda d: d.execute_script("return window.__downloaded_csv_data;")
        )
        self.assertIsNotNone(csv_data)
        
        lines = [line.strip() for line in csv_data.strip().split("\n") if line.strip()]
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0], '"NAME","AGE"')
        self.assertEqual(lines[1], '"*** (Protected Name, Lock)","12"')
        self.assertEqual(lines[2], '"John Doe","45"')
        
        self.log("-> SUCCESS: Preserved HIPAA masking cells inside exported CSV: " + str(lines))
        
        # Capture a screenshot
        try:
            screenshots_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "screenshots"))
            os.makedirs(screenshots_dir, exist_ok=True)
            screenshot_path = os.path.join(screenshots_dir, "19_CSV_Export_Dataset.png")
            driver.save_screenshot(screenshot_path)
            self.log(f"-> Captured CSV export screenshot: {screenshot_path}")
        except Exception as e:
            self.log(f"-> Failed to capture CSV screenshot: {e}")
            
        self._test_has_failed = False
        self.logout()

    def test_21_query_feedback_widget(self):
        self.log("[Test 21] Testing RLHF query feedback widget thumbs ratings and comments...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)
        
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        
        # 1. Append mock assistant response
        driver.execute_script("""
            appendAssistantResponse(
                "SELECT * FROM vitals WHERE patient_id = 5",
                [[5, "BP", "120/80"]],
                {"input": 12, "output": 15, "total": 27},
                false,
                "Vitals for patient 5",
                95.0,
                {},
                "gpt-4o-mini",
                0,
                false,
                {},
                0.0,
                "Show vital records for patient 5",
                [],
                0.0,
                [],
                [],
                [],
                ""
            );
        """)
        time.sleep(1)
        
        # 2. Check widget buttons are displayed
        feedback_widget = WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "feedback-widget"))
        )
        self.assertTrue(feedback_widget.is_displayed())
        
        up_btn = feedback_widget.find_element(By.CLASS_NAME, "upvote")
        down_btn = feedback_widget.find_element(By.CLASS_NAME, "downvote")
        self.assertTrue(up_btn.is_displayed())
        self.assertTrue(down_btn.is_displayed())
        
        # 3. Test thumbs-up rating click
        up_btn.click()
        time.sleep(1)
        self.assertIn("active", up_btn.get_attribute("class"))
        self.assertNotIn("active", down_btn.get_attribute("class"))
        self.log("-> Upvote button set active state.")
        
        # 4. Test thumbs-down rating click (switches active and reveals suggestion form)
        down_btn.click()
        time.sleep(1)
        self.assertIn("active", down_btn.get_attribute("class"))
        self.assertNotIn("active", up_btn.get_attribute("class"))
        self.log("-> Downvote button toggled, upvote cleared.")
        
        # 5. Check if suggestion text card is rendered
        form_card = WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "feedback-form-card"))
        )
        self.assertTrue(form_card.is_displayed())
        
        textarea = form_card.find_element(By.TAG_NAME, "textarea")
        submit_btn = form_card.find_element(By.CLASS_NAME, "feedback-submit-btn")
        
        # 6. Enter feedback message and submit
        feedback_text = "E2E Test: Suggest checking heart rate fields."
        textarea.send_keys(feedback_text)
        submit_btn.click()
        time.sleep(2)
        
        # 7. Verify feedback logged in database
        import sqlite3
        db_path = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend", "cache.db"))
        self.assertTrue(os.path.exists(db_path))
        
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT comment FROM query_feedback WHERE rating = -1 ORDER BY id DESC LIMIT 1")
        row = cursor.fetchone()
        conn.close()
        
        self.assertIsNotNone(row)
        self.assertEqual(row[0], feedback_text)
        self.log("-> SUCCESS: Feedback comment correctly saved to query_feedback table in cache.db.")
        
        # Capture screenshot
        try:
            screenshots_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "screenshots"))
            os.makedirs(screenshots_dir, exist_ok=True)
            screenshot_path = os.path.join(screenshots_dir, "20_Feedback_Widget_Suggestion.png")
            driver.save_screenshot(screenshot_path)
            self.log(f"-> Captured feedback suggestion screenshot: {screenshot_path}")
        except Exception as e:
            self.log(f"-> Failed to capture feedback screenshot: {e}")
            
        self._test_has_failed = False
        self.logout()

    def test_22_multi_tenant_routing(self):
        self.log("[Test 22] Testing dynamic multi-tenant routing based on authenticated user tenant_id...")
        driver = self.driver
        
        # 1. Log in as doctor (Tenant B)
        self.login("doctor", DOCTOR_PASSWORD)
        
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        
        # 2. Submit query for patient 1 full_name
        input_box = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "user-input"))
        )
        self.driver.execute_script("arguments[0].focus();", input_box)
        time.sleep(0.5)
        input_box.clear()
        input_box.send_keys("SELECT full_name FROM patients WHERE patient_id = 1;")
        time.sleep(0.5)
        
        send_btn = driver.find_element(By.ID, "send-button")
        send_btn.click()
        
        # Wait for results to render
        time.sleep(8)
        
        # 3. Assert Tenant B specific patient name is returned
        result_table = WebDriverWait(driver, 45).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "result-table"))
        )
        self.assertTrue(result_table.is_displayed())
        self.assertTrue("T*****" in result_table.text and "P******" in result_table.text and "1" in result_table.text)
        self.log("-> SUCCESS: Dynamic tenant database routed correctly to ehr_data_tenant_b.db.")
        
        # Capture screenshot for Tenant B success
        try:
            screenshots_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "screenshots"))
            os.makedirs(screenshots_dir, exist_ok=True)
            screenshot_path = os.path.join(screenshots_dir, "21_Tenant_B_Dynamic_Routing_Success.png")
            driver.save_screenshot(screenshot_path)
            self.log(f"-> Captured Tenant B routing success screenshot: {screenshot_path}")
        except Exception as e:
            self.log(f"-> Failed to capture Tenant B screenshot: {e}")
            
        self.logout()
        
        # 4. Log in as researcher (Default Tenant)
        self.login("researcher", RESEARCHER_PASSWORD)
        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )
        
        # 5. Submit same query for patient 1
        input_box = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "user-input"))
        )
        self.driver.execute_script("arguments[0].focus();", input_box)
        time.sleep(0.5)
        input_box.clear()
        input_box.send_keys("SELECT full_name FROM patients WHERE patient_id = 1;")
        time.sleep(0.5)
        
        send_btn = driver.find_element(By.ID, "send-button")
        send_btn.click()
        
        # Wait for results
        time.sleep(8)
        
        # 6. Assert standard/default patient name is returned (not Tenant B)
        result_table = WebDriverWait(driver, 45).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "result-table"))
        )
        self.assertTrue(result_table.is_displayed())
        self.assertNotIn("T***** B P******", result_table.text)
        self.log("-> SUCCESS: Dynamic tenant database routed correctly to ehr_data.db for default tenant.")
        
        self._test_has_failed = False
        self.logout()

    def test_23_ontology_sidebar_and_benchmarks(self):
        self.log("[Test 23] Testing Ontology Sidebar Inspector and Genie Benchmarks tab...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)

        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )

        # 1. Click Ontology sidebar tab and verify concepts & axioms render
        onto_tab = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "tab-btn-ontology"))
        )
        onto_tab.click()

        onto_panel = WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.ID, "sidebar-ontology-panel"))
        )
        WebDriverWait(driver, 10).until(
            lambda d: "EmergencyEncounter" in onto_panel.text and "High_Blood_Pressure" in onto_panel.text
        )
        self.log("-> SUCCESS: Ontology sidebar rendered concepts and clinical axioms.")

        screenshots_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "screenshots"))
        os.makedirs(screenshots_dir, exist_ok=True)
        driver.save_screenshot(os.path.join(screenshots_dir, "22_Ontology_Sidebar_Inspector.png"))

        # 2. Open Settings Configurator -> Benchmarks tab -> Run Benchmarks
        settings_btn = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "settings-toggle-btn"))
        )
        settings_btn.click()

        bench_tab_btn = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, ".settings-tab-btn[data-tab='tab-benchmarks']"))
        )
        bench_tab_btn.click()

        run_bench_btn = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "run-benchmarks-btn"))
        )
        run_bench_btn.click()

        bench_summary = WebDriverWait(driver, 15).until(
            EC.visibility_of_element_located((By.ID, "benchmarks-summary"))
        )
        WebDriverWait(driver, 15).until(
            lambda d: "Benchmark Score" in bench_summary.text
        )
        self.assertIn("100%", bench_summary.text)
        driver.save_screenshot(os.path.join(screenshots_dir, "23_Genie_Benchmarks_Suite.png"))
        self.log("-> SUCCESS: Genie Benchmarks executed and rendered 100% score.")

        close_btn = driver.find_element(By.ID, "close-settings-btn")
        close_btn.click()

        self._test_has_failed = False
        self.logout()

    def test_24_genie_clarification_and_deep_analysis(self):
        self.log("[Test 24] Testing Genie Clarification flow, Assumptions, Follow-ups, and Deep Analysis toggle...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)

        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )

        # 1. Submit ambiguous query -> expect Clarification Card
        input_box = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "user-input"))
        )
        input_box.clear()
        input_box.send_keys("top departments")
        driver.find_element(By.ID, "send-button").click()

        clarify_card = WebDriverWait(driver, 15).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "clarification-card"))
        )
        self.assertIn("Clarification Needed", clarify_card.text)
        screenshots_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "screenshots"))
        os.makedirs(screenshots_dir, exist_ok=True)
        driver.save_screenshot(os.path.join(screenshots_dir, "24_Genie_Clarification_Card.png"))
        self.log("-> SUCCESS: Clarification card displayed with interactive option chips.")

        # 2. Click a clarification chip -> expect SQL result + Assumptions + Follow-ups
        chip = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CLASS_NAME, "clarify-chip"))
        )
        chip.click()

        WebDriverWait(driver, 45).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "result-table"))
        )
        assumptions_box = WebDriverWait(driver, 15).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "assumptions-box"))
        )
        self.assertIn("How I interpreted this", assumptions_box.text)
        followup_chips = driver.find_elements(By.CLASS_NAME, "followup-chip")
        self.assertGreaterEqual(len(followup_chips), 1)
        driver.save_screenshot(os.path.join(screenshots_dir, "25_Genie_Assumptions_and_Followups.png"))
        self.log("-> SUCCESS: Assumptions box and Follow-up chips rendered.")

        # 3. Verify Deep Analysis toggle button state
        deep_btn = driver.find_element(By.ID, "deep-research-toggle")
        deep_btn.click()
        self.assertIn("active", deep_btn.get_attribute("class"))
        self.log("-> SUCCESS: Deep Analysis mode toggle verified.")

        self._test_has_failed = False
        self.logout()

    def test_25_ontology_editor_and_live_benchmark_ui(self):
        self.log("[Test 25] Testing Admin Ontology Editor tab and Benchmark Live LLM toggle...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)

        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )

        settings_btn = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "settings-toggle-btn"))
        )
        settings_btn.click()

        # 1. Open Ontology Editor tab and verify JSON editor loads & saves
        onto_editor_tab = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, ".settings-tab-btn[data-tab='tab-ontology']"))
        )
        onto_editor_tab.click()

        editor = WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.ID, "ontology-json-editor"))
        )
        WebDriverWait(driver, 10).until(
            lambda d: "EmergencyEncounter" in editor.get_attribute("value")
        )
        driver.find_element(By.ID, "save-ontology-btn").click()

        status_el = WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.ID, "ontology-editor-status"))
        )
        WebDriverWait(driver, 10).until(
            lambda d: "Ontology updated" in status_el.text
        )

        screenshots_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "screenshots"))
        os.makedirs(screenshots_dir, exist_ok=True)
        driver.save_screenshot(os.path.join(screenshots_dir, "26_Ontology_Editor_UI.png"))

        # 2. Verify Live LLM Mode toggle exists in Benchmarks tab
        bench_tab_btn = driver.find_element(By.CSS_SELECTOR, ".settings-tab-btn[data-tab='tab-benchmarks']")
        bench_tab_btn.click()
        live_toggle = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "benchmarks-live-llm-toggle"))
        )
        self.assertFalse(live_toggle.is_selected())

        driver.find_element(By.ID, "close-settings-btn").click()
        self._test_has_failed = False
        self.logout()

    def test_26_semantic_intelligence_tab(self):
        self.log("[Test 26] Testing Semantic Intelligence & Auto-Discovery tab in Admin Configurator...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)

        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )

        settings_btn = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "settings-toggle-btn"))
        )
        settings_btn.click()

        intel_tab = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, ".settings-tab-btn[data-tab='tab-intelligence']"))
        )
        intel_tab.click()

        banner = WebDriverWait(driver, 15).until(
            EC.visibility_of_element_located((By.ID, "vector-library-stats-banner"))
        )
        WebDriverWait(driver, 15).until(
            lambda d: "Vector Few-Shot Library:" in banner.text
        )

        screenshots_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "screenshots"))
        os.makedirs(screenshots_dir, exist_ok=True)
        driver.save_screenshot(os.path.join(screenshots_dir, "27_Semantic_Intelligence_Discovery.png"))
        self.log("-> SUCCESS: Semantic Intelligence & Vector Few-Shot stats rendered.")

        driver.find_element(By.ID, "close-settings-btn").click()
        self._test_has_failed = False
        self.logout()

    def test_27_phase1_ui_streaming_kpi_and_ontology_graph(self):
        self.log("[Test 27] Testing SSE Stream toggle, Visual Ontology Graph SVG, Audit Daemon Scan, and KPI Monitors UI...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)

        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )

        # 1. Enable SSE Stream toggle and submit a query
        sse_btn = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "sse-stream-toggle"))
        )
        sse_btn.click()
        self.assertIn("active", sse_btn.get_attribute("class"))

        input_box = driver.find_element(By.ID, "user-input")
        input_box.clear()
        input_box.send_keys("top departments")
        driver.find_element(By.ID, "send-button").click()

        clarify_card = WebDriverWait(driver, 15).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "clarification-card"))
        )
        self.assertIn("Clarification Needed", clarify_card.text)
        self.log("-> SUCCESS: SSE Stream endpoint delivered clarification response to UI.")

        screenshots_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "screenshots"))
        os.makedirs(screenshots_dir, exist_ok=True)

        # 2. Open Settings Configurator -> Ontology tab -> verify Visual SVG Graph
        driver.find_element(By.ID, "settings-toggle-btn").click()
        WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, ".settings-tab-btn[data-tab='tab-ontology']"))
        ).click()

        svg_el = WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.CSS_SELECTOR, "#ontology-visual-graph svg"))
        )
        self.assertIn("EmergencyEncounter", svg_el.text)
        driver.save_screenshot(os.path.join(screenshots_dir, "28_Visual_Ontology_Graph.png"))
        self.log("-> SUCCESS: Visual Ontology Graph SVG rendered.")

        # 3. Audit Logs tab -> Daemon Scan
        driver.find_element(By.CSS_SELECTOR, ".settings-tab-btn[data-tab='tab-audit-logs']").click()
        WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "run-audit-daemon-scan-btn"))
        ).click()
        banner = WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.ID, "audit-daemon-status-banner"))
        )
        WebDriverWait(driver, 10).until(
            lambda d: "VERIFIED" in banner.text
        )
        self.log("-> SUCCESS: Audit Verification Daemon scan verified.")

        # 4. KPI Monitors tab -> Create, Evaluate, Screenshot, Delete
        driver.find_element(By.CSS_SELECTOR, ".settings-tab-btn[data-tab='tab-kpi-monitors']").click()
        WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.ID, "kpi-name-input"))
        ).send_keys("Selenium Patient Count Monitor")
        driver.find_element(By.ID, "kpi-sql-input").send_keys("SELECT COUNT(*) FROM patients")
        driver.find_element(By.ID, "create-kpi-monitor-btn").click()

        kpi_list = WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.ID, "kpi-monitors-list"))
        )
        WebDriverWait(driver, 10).until(
            lambda d: "Selenium Patient Count Monitor" in kpi_list.text
        )

        driver.find_element(By.ID, "run-kpi-monitors-btn").click()
        WebDriverWait(driver, 10).until(
            lambda d: "[ALERT]" in kpi_list.text
        )
        driver.save_screenshot(os.path.join(screenshots_dir, "29_KPI_Monitors_UI.png"))
        self.log("-> SUCCESS: KPI Monitor created, evaluated, and alerted.")

        # Cleanup created monitor
        del_btn = kpi_list.find_element(By.XPATH, ".//button[contains(text(), 'Delete')]")
        del_btn.click()

        driver.find_element(By.ID, "close-settings-btn").click()
        self._test_has_failed = False
        self.logout()

    def test_28_phase2_phase3_pin_kpi_and_brief_export(self):
        self.log("[Test 28] Testing Phase 3 Pin as KPI Monitor and Export Executive Brief (.md) from Chat...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)

        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )

        # Submit a SQL query so result card renders with Pin KPI and Export Brief buttons
        input_box = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "user-input"))
        )
        input_box.clear()
        input_box.send_keys("SELECT COUNT(*) AS patient_count FROM patients;")
        driver.find_element(By.ID, "send-button").click()

        WebDriverWait(driver, 45).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "result-table"))
        )

        pin_btn = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CLASS_NAME, "pin-kpi-btn"))
        )
        export_brief_btn = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CLASS_NAME, "export-brief-btn"))
        )
        self.assertTrue(export_brief_btn.is_displayed())

        pin_btn.click()
        WebDriverWait(driver, 10).until(
            lambda d: "Pinned!" in pin_btn.text
        )
        export_brief_btn.click()

        screenshots_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "screenshots"))
        os.makedirs(screenshots_dir, exist_ok=True)
        driver.save_screenshot(os.path.join(screenshots_dir, "30_Pin_KPI_and_Export_Brief.png"))
        self.log("-> SUCCESS: Pin KPI and Export Brief (.md) verified in chat UI.")

        self._test_has_failed = False
        self.logout()

    def test_29_phase1_uc_governance_and_lineage(self):
        self.log("[Test 29] Testing Unity Catalog Lineage Graph & Sensitivity Tags in Audit Logs tab...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)

        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )

        driver.find_element(By.ID, "settings-toggle-btn").click()
        WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, ".settings-tab-btn[data-tab='tab-audit-logs']"))
        ).click()

        WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "load-catalog-lineage-btn"))
        ).click()

        panel = WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.ID, "catalog-lineage-panel"))
        )
        WebDriverWait(driver, 10).until(
            lambda d: "Catalog Lineage Graph:" in panel.text and "PHI" in panel.text
        )

        screenshots_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "screenshots"))
        os.makedirs(screenshots_dir, exist_ok=True)
        driver.save_screenshot(os.path.join(screenshots_dir, "31_UC_Governance_Lineage_Graph.png"))
        self.log("-> SUCCESS: Unity Catalog Lineage Graph and sensitivity tags rendered.")

        driver.find_element(By.ID, "close-settings-btn").click()
        self._test_has_failed = False
        self.logout()

    def test_30_phase2_genie_spaces_and_dashboards(self):
        self.log("[Test 30] Testing Genie Space Selector, Pin to Dashboard, and Lakeview Dashboards modal...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)

        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )

        # 1. Verify Genie Space selector populates
        space_sel = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "genie-space-select"))
        )
        space_sel.click()
        WebDriverWait(driver, 10).until(
            lambda d: len(space_sel.find_elements(By.TAG_NAME, "option")) >= 3
        )

        # 2. Run query and Pin to Dashboard
        inp = driver.find_element(By.ID, "user-input")
        inp.clear()
        inp.send_keys("SELECT COUNT(*) AS total_patients FROM patients;")
        driver.find_element(By.ID, "send-button").click()

        WebDriverWait(driver, 45).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "result-table"))
        )
        pin_dash_btn = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CLASS_NAME, "pin-dashboard-btn"))
        )
        pin_dash_btn.click()
        WebDriverWait(driver, 10).until(
            lambda d: "Dashboard Pinned!" in pin_dash_btn.text
        )

        # 3. Open Lakeview Dashboards modal, Refresh All, and capture screenshot
        driver.find_element(By.ID, "open-dashboards-btn").click()
        grid = WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.ID, "dashboard-widgets-grid"))
        )
        WebDriverWait(driver, 10).until(
            lambda d: "SELECT COUNT(*) AS total_patients FROM patients" in grid.text
        )
        driver.find_element(By.ID, "refresh-dashboard-btn").click()
        time.sleep(1)

        screenshots_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "screenshots"))
        os.makedirs(screenshots_dir, exist_ok=True)
        driver.save_screenshot(os.path.join(screenshots_dir, "32_Genie_Spaces_and_Dashboards.png"))
        self.log("-> SUCCESS: Genie Spaces & Lakeview Dashboards modal verified.")

        # Cleanup pinned widget & close modal
        del_btn = grid.find_element(By.XPATH, ".//button[contains(text(), 'Remove')]")
        del_btn.click()
        time.sleep(0.5)
        driver.find_element(By.ID, "close-dashboards-btn").click()

        self._test_has_failed = False
        self.logout()

    def test_31_phase5_lakehouse_drift_and_quality(self):
        self.log("[Test 31] Testing Lakehouse Schema Drift & Data Quality monitoring UI...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)

        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )

        driver.find_element(By.ID, "settings-toggle-btn").click()
        WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, ".settings-tab-btn[data-tab='tab-kpi-monitors']"))
        ).click()

        WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "check-lakehouse-drift-btn"))
        ).click()

        panel = WebDriverWait(driver, 15).until(
            EC.visibility_of_element_located((By.ID, "lakehouse-drift-panel"))
        )
        WebDriverWait(driver, 15).until(
            lambda d: "Schema Drift: NO DRIFT" in panel.text and "Data Quality:" in panel.text
        )

        screenshots_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "screenshots"))
        os.makedirs(screenshots_dir, exist_ok=True)
        driver.save_screenshot(os.path.join(screenshots_dir, "33_Lakehouse_Drift_and_Quality.png"))
        self.log("-> SUCCESS: Lakehouse Schema Drift & Data Quality UI verified.")

        driver.find_element(By.ID, "close-settings-btn").click()
        self._test_has_failed = False
        self.logout()

    def test_32_maturity_phase1_ai_ops_and_connectors(self):
        self.log("[Test 32] Testing Admin AI Ops & Multi-Cloud Connectors tab...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)

        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )

        driver.find_element(By.ID, "settings-toggle-btn").click()
        WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, ".settings-tab-btn[data-tab='tab-ai-ops']"))
        ).click()

        tel_panel = WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.ID, "ai-gateway-telemetry-panel"))
        )
        WebDriverWait(driver, 10).until(
            lambda d: "Provider Chain" in tel_panel.text
        )

        # Register a new connector via UI
        driver.find_element(By.ID, "connector-name-input").send_keys("selenium_pg_warehouse")
        driver.find_element(By.ID, "connector-uri-input").send_keys("postgresql://user:pass@localhost:5432/ehr")
        driver.find_element(By.ID, "register-connector-btn").click()

        conn_panel = WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.ID, "connectors-list-panel"))
        )
        WebDriverWait(driver, 10).until(
            lambda d: "selenium_pg_warehouse" in conn_panel.text
        )

        screenshots_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "screenshots"))
        os.makedirs(screenshots_dir, exist_ok=True)
        driver.save_screenshot(os.path.join(screenshots_dir, "34_AI_Ops_and_Connectors_UI.png"))
        self.log("-> SUCCESS: AI Ops & Multi-Cloud Connectors UI verified.")

        driver.find_element(By.ID, "close-settings-btn").click()
        self._test_has_failed = False
        self.logout()

    def test_33_maturity_phase2_visual_dashboards_and_alerting(self):
        self.log("[Test 33] Testing Visual Lakeview Dashboards (Chart.js + KPI Card + Filter + Auto-Refresh)...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)

        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )

        # 1. Run a multi-row aggregation query and pin it (renders as Chart.js canvas)
        inp = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "user-input"))
        )
        inp.clear()
        inp.send_keys("SELECT gender, COUNT(*) AS cnt FROM patients GROUP BY gender;")
        driver.find_element(By.ID, "send-button").click()

        WebDriverWait(driver, 45).until(
            EC.visibility_of_element_located((By.CLASS_NAME, "result-table"))
        )
        pin_dash_btn = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CLASS_NAME, "pin-dashboard-btn"))
        )
        pin_dash_btn.click()
        WebDriverWait(driver, 10).until(
            lambda d: "Dashboard Pinned!" in pin_dash_btn.text
        )

        # 2. Open Dashboards modal and verify Chart.js canvas, filter bar, and auto-refresh toggle
        driver.find_element(By.ID, "open-dashboards-btn").click()
        grid = WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.ID, "dashboard-widgets-grid"))
        )
        WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.CSS_SELECTOR, "#dashboard-widgets-grid canvas"))
        )
        auto_toggle = driver.find_element(By.ID, "dashboard-autorefresh-toggle")
        auto_toggle.click()
        self.assertTrue(auto_toggle.is_selected())
        auto_toggle.click()

        screenshots_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "screenshots"))
        os.makedirs(screenshots_dir, exist_ok=True)
        driver.save_screenshot(os.path.join(screenshots_dir, "35_Visual_Lakeview_Dashboard_Charts.png"))
        self.log("-> SUCCESS: Visual Chart.js widget rendered inside Lakeview Dashboards.")

        # Cleanup
        del_btn = grid.find_element(By.XPATH, ".//button[contains(text(), 'Remove')]")
        del_btn.click()
        time.sleep(0.5)
        driver.find_element(By.ID, "close-dashboards-btn").click()

        self._test_has_failed = False
        self.logout()

    def test_34_release_phase2_collaborative_dashboards(self):
        self.log("[Test 34] Testing Collaborative Dashboards (WebSocket Live Sync, Visibility & Share Link)...")
        driver = self.driver
        self.login("admin", ADMIN_PASSWORD)

        WebDriverWait(driver, 10).until(
            EC.text_to_be_present_in_element((By.ID, "status-text"), "Connected")
        )

        driver.find_element(By.ID, "open-dashboards-btn").click()
        ws_status = WebDriverWait(driver, 10).until(
            EC.visibility_of_element_located((By.ID, "dashboard-ws-status"))
        )
        WebDriverWait(driver, 10).until(
            lambda d: "Live Sync" in ws_status.text
        )

        vis_sel = driver.find_element(By.ID, "dashboard-visibility-select")
        vis_sel.send_keys("shared")
        share_btn = driver.find_element(By.ID, "share-dashboard-btn")
        share_btn.click()
        WebDriverWait(driver, 5).until(
            lambda d: "Copied!" in share_btn.text
        )

        screenshots_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "screenshots"))
        os.makedirs(screenshots_dir, exist_ok=True)
        driver.save_screenshot(os.path.join(screenshots_dir, "36_Collaborative_Dashboards_WS.png"))
        self.log("-> SUCCESS: Collaborative Dashboards WebSocket Live Sync & Share verified.")

        driver.find_element(By.ID, "close-dashboards-btn").click()
        self._test_has_failed = False
        self.logout()

if __name__ == "__main__":
    unittest.main()
