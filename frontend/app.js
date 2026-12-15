const API_BASE = "http://127.0.0.1:8000/api";

// Session Thread ID & History Dropdown Helpers
function getOrCreateThreadId() {
    let threadId = localStorage.getItem("thread_id");
    if (!threadId) {
        threadId = (typeof crypto !== 'undefined' && crypto.randomUUID) ? crypto.randomUUID() : 'thread_' + Math.random().toString(36).substring(2, 11);
        localStorage.setItem("thread_id", threadId);
    }
    return threadId;
}

function resetChatSession() {
    const newThreadId = (typeof crypto !== 'undefined' && crypto.randomUUID) ? crypto.randomUUID() : 'thread_' + Math.random().toString(36).substring(2, 11);
    localStorage.setItem("thread_id", newThreadId);
    loadChatSessions(); // Update highlight in dropdown

    const messages = Array.from(chatMessages.children);
    messages.forEach(child => {
        if (child !== welcomeView) {
            child.remove();
        }
    });

    if (welcomeView) {
        welcomeView.style.display = "";
    }
}

function getChatSessions() {
    try {
        const sessions = localStorage.getItem("chat_sessions");
        return sessions ? JSON.parse(sessions) : [];
    } catch (e) {
        return [];
    }
}

function saveChatSession(threadId, firstQuestion) {
    if (!firstQuestion || firstQuestion.trim() === "") return;
    
    let title = firstQuestion.trim();
    if (title.length > 45) {
        title = title.substring(0, 42) + "...";
    }
    
    let sessions = getChatSessions();
    const existingIndex = sessions.findIndex(s => s.threadId === threadId);
    
    if (existingIndex >= 0) {
        sessions[existingIndex].timestamp = new Date().toLocaleString();
    } else {
        sessions.unshift({
            threadId: threadId,
            title: title,
            timestamp: new Date().toLocaleString()
        });
    }
    
    sessions = sessions.slice(0, 15);
    localStorage.setItem("chat_sessions", JSON.stringify(sessions));
    loadChatSessions();
}

function loadChatSessions() {
    const listEl = document.getElementById("sidebar-history-list");
    if (!listEl) return;
    
    let sessions = getChatSessions();
    const activeThreadId = getOrCreateThreadId();
    
    // Filter sessions by search term
    const searchInput = document.getElementById("history-search-input");
    const searchTerm = searchInput ? searchInput.value.trim().toLowerCase() : "";
    
    if (searchTerm) {
        sessions = sessions.filter(s => s.title.toLowerCase().includes(searchTerm));
    }
    
    if (sessions.length === 0) {
        listEl.innerHTML = searchTerm 
            ? `<div class="history-item empty">No matching chats</div>`
            : `<div class="history-item empty">No past chats</div>`;
        return;
    }
    
    listEl.innerHTML = "";
    
    // Grouping by Date
    const todayStr = new Date().toDateString();
    const yesterday = new Date();
    yesterday.setDate(yesterday.getDate() - 1);
    const yesterdayStr = yesterday.toDateString();
    
    const groups = {
        today: [],
        yesterday: [],
        older: []
    };
    
    const parseSessionDate = (ts) => {
        if (!ts) return new Date(0);
        const ddmmyyyy = String(ts).match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})/);
        if (ddmmyyyy) {
            const d = parseInt(ddmmyyyy[1], 10);
            const m = parseInt(ddmmyyyy[2], 10) - 1;
            const y = parseInt(ddmmyyyy[3], 10);
            const candidate = new Date(y, m, d);
            if (!isNaN(candidate.getTime())) return candidate;
        }
        return new Date(ts);
    };

    sessions.forEach(session => {
        try {
            const dateObj = parseSessionDate(session.timestamp);
            const dateStr = dateObj.toDateString();
            if (dateStr === todayStr) {
                groups.today.push(session);
            } else if (dateStr === yesterdayStr) {
                groups.yesterday.push(session);
            } else {
                groups.older.push(session);
            }
        } catch (e) {
            groups.older.push(session);
        }
    });
    
    const renderGroup = (headerText, groupSessions) => {
        if (groupSessions.length === 0) return;
        
        const header = document.createElement("div");
        header.className = "history-group-header";
        header.innerHTML = `<span>${headerText}</span>`;
        listEl.appendChild(header);
        
        groupSessions.forEach(session => {
            const item = document.createElement("div");
            item.className = "history-item";
            if (session.threadId === activeThreadId) {
                item.classList.add("active");
            }
            
            let displayTime = session.timestamp.split(',')[0];
            
            item.innerHTML = `
                <div class="session-title" title="${session.title}">${session.title}</div>
                <div class="session-meta">
                    <span><i class="fa-solid fa-clock"></i> ${displayTime}</span>
                    <span style="opacity: 0.6; font-size: 0.6rem;">${session.threadId.substring(0, 8)}...</span>
                </div>
            `;
            
            item.addEventListener("click", () => {
                if (session.threadId !== activeThreadId) {
                    switchChatSession(session.threadId);
                }
            });
            
            listEl.appendChild(item);
        });
    };
    
    renderGroup("Today", groups.today);
    renderGroup("Yesterday", groups.yesterday);
    renderGroup("Older", groups.older);
}

async function switchChatSession(threadId) {
    localStorage.setItem("thread_id", threadId);
    loadChatSessions();
    
    const messages = Array.from(chatMessages.children);
    messages.forEach(child => {
        if (child !== welcomeView) {
            child.remove();
        }
    });
    
    if (welcomeView) {
        welcomeView.style.display = "none";
    }
    
    const loaderId = appendTypingIndicator();
    scrollToBottom();
    
    try {
        const headers = getAuthHeaders();
        const response = await fetch(`${API_BASE}/history/${threadId}`, {
            headers: headers
        });
        
        removeTypingIndicator(loaderId);
        
        if (response.status === 401) {
            localStorage.removeItem("access_token");
            document.getElementById("login-overlay").style.display = "flex";
            appendAssistantError("Your session has expired. Please authenticate.");
            return;
        }
        
        if (!response.ok) {
            throw new Error(`Server returned HTTP ${response.status}`);
        }
        
        const data = await response.json();
        if (data.success && data.history) {
            if (data.history.length === 0) {
                if (welcomeView) welcomeView.style.display = "";
            } else {
                data.history.forEach(turn => {
                    appendMessage(turn.question, "user");
                    appendAssistantResponse(
                        turn.query,
                        turn.result || "No records found or empty query output.",
                        null,
                        false,
                        turn.summary,
                        null,
                        null,
                        "sarvam-105b",
                        0,
                        false,
                        {},
                        0.0,
                        turn.question,
                        [],
                        0.0,
                        [],
                        [],
                        [],
                        ""
                    );
                });
            }
        } else {
            appendAssistantError("Failed to retrieve chat history from server.");
        }
    } catch (err) {
        console.error("Failed to load chat history:", err);
        removeTypingIndicator(loaderId);
        appendAssistantError("Could not retrieve session history. Check network connection.");
    }
    scrollToBottom();
}

// DOM Elements
const statusBadge = document.getElementById("status-badge");
const statusText = document.getElementById("status-text");
const dialectContainer = document.getElementById("dialect-container");
const dialectVal = document.getElementById("dialect-val");
const schemaLoading = document.getElementById("schema-loading");
const tableListContainer = document.getElementById("table-list-container");
const chatMessages = document.getElementById("chat-messages");
const welcomeView = document.getElementById("welcome-view");
const queryForm = document.getElementById("query-form");
const userInput = document.getElementById("user-input");
const sendButton = document.getElementById("send-button");

// On Load: Check auth, fetch schema metadata, and initialize collapsible sidebar
window.addEventListener("DOMContentLoaded", () => {
    initSidebarCollapse();
    initLogout();
    getOrCreateThreadId();
    loadChatSessions();

    const sidebarNewChatBtn = document.getElementById("sidebar-new-chat-btn");
    if (sidebarNewChatBtn) {
        sidebarNewChatBtn.addEventListener("click", resetChatSession);
    }

    // Sidebar search input listener
    const searchInput = document.getElementById("history-search-input");
    if (searchInput) {
        searchInput.addEventListener("input", () => {
            loadChatSessions();
        });
    }

    // Sidebar tabs toggle logic
    const tabBtnHistory = document.getElementById("tab-btn-history");
    const tabBtnSchema = document.getElementById("tab-btn-schema");
    const tabBtnOntology = document.getElementById("tab-btn-ontology");
    const panelHistory = document.getElementById("sidebar-history-panel");
    const panelSchema = document.getElementById("sidebar-schema-panel");
    const panelOntology = document.getElementById("sidebar-ontology-panel");

    const activateSidebarTab = (activeBtn, activePanel) => {
        [tabBtnHistory, tabBtnSchema, tabBtnOntology].forEach(b => b && b.classList.remove("active"));
        [panelHistory, panelSchema, panelOntology].forEach(p => p && p.classList.remove("active"));
        if (activeBtn) activeBtn.classList.add("active");
        if (activePanel) activePanel.classList.add("active");
    };

    if (tabBtnHistory && tabBtnSchema && panelHistory && panelSchema) {
        tabBtnHistory.addEventListener("click", () => activateSidebarTab(tabBtnHistory, panelHistory));
        tabBtnSchema.addEventListener("click", () => activateSidebarTab(tabBtnSchema, panelSchema));
        if (tabBtnOntology && panelOntology) {
            tabBtnOntology.addEventListener("click", () => {
                activateSidebarTab(tabBtnOntology, panelOntology);
                loadOntologySidebar();
            });
        }
    }

    // Deep Analysis & SSE Stream toggle buttons
    const deepResearchToggle = document.getElementById("deep-research-toggle");
    if (deepResearchToggle) {
        deepResearchToggle.addEventListener("click", () => {
            deepResearchToggle.classList.toggle("active");
        });
    }
    const sseStreamToggle = document.getElementById("sse-stream-toggle");
    if (sseStreamToggle) {
        sseStreamToggle.addEventListener("click", () => {
            sseStreamToggle.classList.toggle("active");
        });
    }

    // Audit Daemon Scan & Catalog Lineage buttons
    const auditDaemonBtn = document.getElementById("run-audit-daemon-scan-btn");
    if (auditDaemonBtn) {
        auditDaemonBtn.addEventListener("click", runAuditDaemonScanUI);
    }
    const lineageBtn = document.getElementById("load-catalog-lineage-btn");
    if (lineageBtn) {
        lineageBtn.addEventListener("click", loadCatalogLineageUI);
    }

    // KPI Monitors tab & actions
    const kpiTabBtn = document.querySelector(".settings-tab-btn[data-tab='tab-kpi-monitors']");
    if (kpiTabBtn) {
        kpiTabBtn.addEventListener("click", loadKPIMonitorsUI);
    }
    const createKpiBtn = document.getElementById("create-kpi-monitor-btn");
    if (createKpiBtn) {
        createKpiBtn.addEventListener("click", createKPIMonitorUI);
    }
    const runKpiBtn = document.getElementById("run-kpi-monitors-btn");
    if (runKpiBtn) {
        runKpiBtn.addEventListener("click", runKPIMonitorsUI);
    }
    const driftBtn = document.getElementById("check-lakehouse-drift-btn");
    if (driftBtn) {
        driftBtn.addEventListener("click", checkLakehouseDriftUI);
    }

    // AI Ops & Multi-Cloud Connectors tab
    const aiOpsTabBtn = document.querySelector(".settings-tab-btn[data-tab='tab-ai-ops']");
    if (aiOpsTabBtn) {
        aiOpsTabBtn.addEventListener("click", loadAIOpsUI);
    }
    const refreshAiOpsBtn = document.getElementById("refresh-ai-ops-btn");
    if (refreshAiOpsBtn) {
        refreshAiOpsBtn.addEventListener("click", loadAIOpsUI);
    }
    const regConnBtn = document.getElementById("register-connector-btn");
    if (regConnBtn) {
        regConnBtn.addEventListener("click", registerConnectorUI);
    }

    // Genie Spaces & Lakeview Dashboards
    const spaceSelect = document.getElementById("genie-space-select");
    if (spaceSelect) {
        spaceSelect.addEventListener("focus", loadGenieSpaces);
        if (localStorage.getItem("access_token")) loadGenieSpaces();
    }
    const openDashBtn = document.getElementById("open-dashboards-btn");
    const dashOverlay = document.getElementById("dashboards-overlay");
    const closeDashBtn = document.getElementById("close-dashboards-btn");
    if (openDashBtn && dashOverlay) {
        openDashBtn.addEventListener("click", () => {
            dashOverlay.style.display = "flex";
            loadDashboardsUI();
        });
    }
    if (closeDashBtn && dashOverlay) {
        closeDashBtn.addEventListener("click", () => {
            dashOverlay.style.display = "none";
            if (window.__dashWS) {
                window.__dashWS.close();
                window.__dashWS = null;
            }
        });
    }
    const visSelect = document.getElementById("dashboard-visibility-select");
    if (visSelect) visSelect.addEventListener("change", updateDashboardVisibilityUI);
    const shareDashBtn = document.getElementById("share-dashboard-btn");
    if (shareDashBtn) shareDashBtn.addEventListener("click", shareDashboardLinkUI);
    const createDashBtn = document.getElementById("create-dashboard-btn");
    if (createDashBtn) createDashBtn.addEventListener("click", createDashboardUI);
    const refreshDashBtn = document.getElementById("refresh-dashboard-btn");
    if (refreshDashBtn) refreshDashBtn.addEventListener("click", refreshDashboardUI);
    const dashSelect = document.getElementById("dashboard-select");
    if (dashSelect) dashSelect.addEventListener("change", renderSelectedDashboard);
    const dashFilter = document.getElementById("dashboard-widget-filter");
    if (dashFilter) dashFilter.addEventListener("input", renderSelectedDashboard);
    const dashAutoRefresh = document.getElementById("dashboard-autorefresh-toggle");
    if (dashAutoRefresh) {
        dashAutoRefresh.addEventListener("change", () => {
            if (window.__dashAutoRefreshTimer) {
                clearInterval(window.__dashAutoRefreshTimer);
                window.__dashAutoRefreshTimer = null;
            }
            if (dashAutoRefresh.checked) {
                window.__dashAutoRefreshTimer = setInterval(refreshDashboardUI, 30000);
            }
        });
    }

    // Genie Benchmarks run button
    const runBenchmarksBtn = document.getElementById("run-benchmarks-btn");
    if (runBenchmarksBtn) {
        runBenchmarksBtn.addEventListener("click", runGenieBenchmarksUI);
    }

    // Ontology Editor tab & save button
    const ontoEditorTabBtn = document.querySelector(".settings-tab-btn[data-tab='tab-ontology']");
    if (ontoEditorTabBtn) {
        ontoEditorTabBtn.addEventListener("click", loadOntologyEditorUI);
    }
    const saveOntoBtn = document.getElementById("save-ontology-btn");
    if (saveOntoBtn) {
        saveOntoBtn.addEventListener("click", saveOntologyEditorUI);
    }

    // Semantic Intelligence & Auto-Discovery
    const scanIntelBtn = document.getElementById("scan-intelligence-btn");
    if (scanIntelBtn) {
        scanIntelBtn.addEventListener("click", scanIntelligenceUI);
    }
    const intelTabBtn = document.querySelector(".settings-tab-btn[data-tab='tab-intelligence']");
    if (intelTabBtn) {
        intelTabBtn.addEventListener("click", scanIntelligenceUI);
    }

    const xSelect = document.getElementById("chart-x-select");
    const ySelect = document.getElementById("chart-y-select");
    const typeSelect = document.getElementById("chart-type-select");
    const downloadBtn = document.getElementById("download-chart-btn");
    
    const handleAxisChange = (changedSelect) => {
        const xSel = document.getElementById("chart-x-select");
        const ySel = document.getElementById("chart-y-select");
        if (!xSel || !ySel) return;
        
        if (xSel.value === ySel.value) {
            if (changedSelect === xSel) {
                let foundNewY = false;
                for (let i = 0; i < ySel.options.length; i++) {
                    const opt = ySel.options[i];
                    if (opt.value !== xSel.value) {
                        ySel.value = opt.value;
                        foundNewY = true;
                        break;
                    }
                }
                if (!foundNewY) {
                    for (let i = 0; i < xSel.options.length; i++) {
                        const opt = xSel.options[i];
                        if (opt.value !== ySel.value) {
                            xSel.value = opt.value;
                            break;
                        }
                    }
                }
            } else {
                let foundNewX = false;
                for (let i = 0; i < xSel.options.length; i++) {
                    const opt = xSel.options[i];
                    if (opt.value !== ySel.value) {
                        xSel.value = opt.value;
                        foundNewX = true;
                        break;
                    }
                }
            }
        }
    };
    
    if (xSelect) {
        xSelect.addEventListener("change", () => {
            handleAxisChange(xSelect);
            renderQueryChart();
        });
    }
    if (ySelect) {
        ySelect.addEventListener("change", () => {
            handleAxisChange(ySelect);
            renderQueryChart();
        });
    }
    if (typeSelect) typeSelect.addEventListener("change", renderQueryChart);
    
    if (downloadBtn) {
        downloadBtn.addEventListener("click", () => {
            const canvas = document.getElementById("query-chart-canvas");
            if (canvas) {
                const link = document.createElement("a");
                link.download = "query-chart.png";
                link.href = canvas.toDataURL("image/png");
                document.body.appendChild(link);
                link.click();
                document.body.removeChild(link);
            }
        });
    }
    
    const token = localStorage.getItem("access_token");
    if (!token) {
        document.getElementById("login-overlay").style.display = "flex";
    } else {
        updateAuthUI();
        fetchSchemaMetadata();
    }
});


// Helper to compile authorization headers
function getAuthHeaders() {
    const token = localStorage.getItem("access_token");
    const headers = {};
    if (token) {
        headers["Authorization"] = `Bearer ${token}`;
    }
    return headers;
}

// Fetch Schema Details from FastAPI
async function fetchSchemaMetadata() {
    try {
        const response = await fetch(`${API_BASE}/metadata`, {
            headers: getAuthHeaders()
        });
        if (response.status === 401) {
            localStorage.removeItem("access_token");
            document.getElementById("login-overlay").style.display = "flex";
            showSchemaError("Session expired or unauthorized. Please authenticate.");
            return;
        }
        if (!response.ok) {
            throw new Error(`HTTP error! status: ${response.status}`);
        }
        const data = await response.json();
        
        if (data.success) {
            // Update Status Badge
            statusBadge.classList.add("connected");
            statusBadge.classList.remove("error");
            statusText.textContent = "Connected";
            
            // Update Dialect
            dialectContainer.style.display = "flex";
            dialectVal.textContent = data.dialect || "sqlite";
            
            // Populate Schema Sidebar
            renderSchema(data.schema);
        } else {
            showSchemaError(data.error || "Failed to load database schema.");
        }
    } catch (error) {
        console.error("Error fetching schema:", error);
        showSchemaError("Connection to backend API failed.");
    }
}

// Render Schema Sidebar List
function renderSchema(schema) {
    schemaLoading.style.display = "none";
    tableListContainer.innerHTML = "";
    
    if (Object.keys(schema).length === 0) {
        tableListContainer.innerHTML = `<li style="font-size: 0.8rem; color: var(--text-muted); font-style: italic;">No tables found</li>`;
        return;
    }
    
    Object.entries(schema).forEach(([tableName, columns]) => {
        const li = document.createElement("li");
        li.className = "table-item";
        
        // Header
        const header = document.createElement("div");
        header.className = "table-header";
        header.innerHTML = `
            <div class="table-name-wrapper">
                <i class="fa-solid fa-table table-icon"></i>
                <span class="schema-helper-link" title="Click to insert table name">${tableName}</span>
            </div>
            <i class="fa-solid fa-chevron-right chevron-icon"></i>
        `;
        
        // Column List Container
        const colList = document.createElement("ul");
        colList.className = "column-list";
        
        columns.forEach(col => {
            const colLi = document.createElement("li");
            colLi.className = "column-item";
            colLi.innerHTML = `<span class="schema-helper-link" title="Click to insert column name">${col}</span>`;
            
            // Column insertion helper
            colLi.querySelector(".schema-helper-link").addEventListener("click", (evt) => {
                evt.stopPropagation();
                insertSchemaTerm(col);
            });
            
            colList.appendChild(colLi);
        });
        
        // Click action: Toggle Active State
        header.addEventListener("click", () => {
            li.classList.toggle("active");
        });

        // Table insertion helper
        const helperLink = header.querySelector(".schema-helper-link");
        helperLink.addEventListener("click", (evt) => {
            evt.stopPropagation(); // Prevent toggling columns
            insertSchemaTerm(tableName);
        });
        
        li.appendChild(header);
        li.appendChild(colList);
        tableListContainer.appendChild(li);
    });
}

// Append clicked terms into the search bar
function insertSchemaTerm(term) {
    const currentText = userInput.value;
    if (!currentText) {
        userInput.value = term + " ";
    } else if (currentText.endsWith(" ")) {
        userInput.value = currentText + term + " ";
    } else {
        userInput.value = currentText + " " + term + " ";
    }
    userInput.focus();
}

// Show Error in Sidebar
function showSchemaError(message) {
    schemaLoading.style.display = "none";
    statusBadge.classList.add("error");
    statusBadge.classList.remove("connected");
    statusText.textContent = "Offline";
    tableListContainer.innerHTML = `
        <li style="font-size: 0.8rem; color: #FCA5A5; padding: 12px; background-color: var(--error-bg); border-radius: 8px; border: 1px solid rgba(239, 68, 68, 0.2)">
            <i class="fa-solid fa-circle-exclamation" style="margin-right: 6px; color: var(--error);"></i>
            ${message}
        </li>
    `;
}

// Form Submission Event
queryForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const question = userInput.value.trim();
    if (!question) return;
    
    submitQuestion(question);
});

// Click Example Questions
function submitExample(question) {
    submitQuestion(question);
}

// Core submit handling
async function submitQuestion(question, options = {}) {
    // Hide welcome view if visible
    if (welcomeView) {
        welcomeView.style.display = "none";
    }
    
    // Append User Message bubble
    appendMessage(question, "user");
    userInput.value = "";
    userInput.blur();
    
    // Add Loader
    const loaderId = appendTypingIndicator();
    scrollToBottom();

    const deepBtn = document.getElementById("deep-research-toggle");
    const sseBtn = document.getElementById("sse-stream-toggle");
    const isDeepResearch = options.deep_research !== undefined ? options.deep_research : (deepBtn ? deepBtn.classList.contains("active") : false);
    const useStreaming = sseBtn ? sseBtn.classList.contains("active") : false;
    const skipClarification = Boolean(options.skip_clarification);
    
    try {
        const headers = getAuthHeaders();
        headers["Content-Type"] = "application/json";

        let data = null;
        if (useStreaming) {
            const response = await fetch(`${API_BASE}/query/stream`, {
                method: "POST",
                headers: headers,
                body: JSON.stringify({
                    question,
                    thread_id: getOrCreateThreadId(),
                    skip_clarification: skipClarification,
                    deep_research: isDeepResearch,
                    space_id: document.getElementById("genie-space-select")?.value || "default"
                })
            });

            if (response.status === 401) {
                removeTypingIndicator(loaderId);
                localStorage.removeItem("access_token");
                document.getElementById("login-overlay").style.display = "flex";
                appendAssistantError("Your session has expired. Please authenticate using the login panel.");
                return;
            }
            if (!response.ok) throw new Error(`Server returned HTTP ${response.status}`);

            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let buffer = "";
            const loaderEl = document.getElementById(loaderId);

            while (true) {
                const { done, value } = await reader.read();
                if (done) break;
                buffer += decoder.decode(value, { stream: true });
                const chunks = buffer.split("\n\n");
                buffer = chunks.pop() || "";
                for (const chunk of chunks) {
                    const dataLine = chunk.split("\n").find(l => l.startsWith("data: "));
                    if (!dataLine) continue;
                    const parsed = JSON.parse(dataLine.slice(6));
                    if (parsed.stage && parsed.stage !== "complete" && loaderEl) {
                        const bubble = loaderEl.querySelector(".typing-bubble");
                        if (bubble) {
                            bubble.innerHTML = `<span style="font-size:0.78rem; color:#c4b5fd;"><i class="fa-solid fa-bolt fa-fade" style="margin-right:6px;"></i>${parsed.message || parsed.stage}</span>`;
                        }
                    } else if (parsed.stage === "complete") {
                        data = parsed;
                    }
                }
            }
            removeTypingIndicator(loaderId);
            if (!data) throw new Error("Stream ended without completion event.");
        } else {
            const response = await fetch(`${API_BASE}/query`, {
                method: "POST",
                headers: headers,
                body: JSON.stringify({
                    question,
                    thread_id: getOrCreateThreadId(),
                    skip_clarification: skipClarification,
                    deep_research: isDeepResearch,
                    space_id: document.getElementById("genie-space-select")?.value || "default"
                })
            });
            
            removeTypingIndicator(loaderId);
            
            if (response.status === 401) {
                localStorage.removeItem("access_token");
                document.getElementById("login-overlay").style.display = "flex";
                appendAssistantError("Your session has expired. Please authenticate using the login panel.");
                return;
            }
            
            if (!response.ok) {
                throw new Error(`Server returned HTTP ${response.status}`);
            }
            
            data = await response.json();
        }
        if (data.success) {
            if (data.needs_clarification) {
                appendClarificationResponse(data.clarification_question, data.clarification_options || []);
            } else {
                saveChatSession(getOrCreateThreadId(), question);
                const genieMeta = {
                    assumptions: data.assumptions || [],
                    followups: data.followups || [],
                    research_steps: data.research_steps || [],
                    ontology_matches: data.ontology_matches || {},
                    matched_values: data.matched_values || []
                };
                appendAssistantResponse(data.query, data.result, data.tokens, data.cached, data.summary, data.latency_ms, data.latency_breakdown, data.model, data.retries, data.is_expert_matched, data.lineage, data.estimated_cost, question, data.retrieved_tables, data.rag_savings_pct, data.retrieved_few_shots, data.scan_breakdown, data.optimizer_advisories, data.raw_plan, genieMeta);
            }
        } else {
            appendAssistantError(data.error || "An error occurred during query generation.");
        }
    } catch (error) {
        console.error("API Query error:", error);
        removeTypingIndicator(loaderId);
        appendAssistantError("Could not connect to the backend server. Make sure the FastAPI app is running.");
    }
    scrollToBottom();
}

// Append User Message to DOM
function appendMessage(text, sender) {
    const time = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    const messageDiv = document.createElement("div");
    messageDiv.className = `message ${sender}`;
    
    const avatarIcon = sender === "user" ? "fa-user" : "fa-robot";
    
    messageDiv.innerHTML = `
        <div class="avatar">
            <i class="fa-solid ${avatarIcon}"></i>
        </div>
        <div class="message-content">
            <div class="bubble">${text}</div>
            <span class="msg-time">${time}</span>
        </div>
    `;
    
    chatMessages.appendChild(messageDiv);
}

// Add Loading Typing Indicator bubble
function appendTypingIndicator() {
    const id = "loader-" + Date.now();
    const indicatorDiv = document.createElement("div");
    indicatorDiv.className = "message assistant";
    indicatorDiv.id = id;
    
    indicatorDiv.innerHTML = `
        <div class="avatar">
            <i class="fa-solid fa-robot"></i>
        </div>
        <div class="message-content">
            <div class="typing-bubble">
                <span class="typing-dot"></span>
                <span class="typing-dot"></span>
                <span class="typing-dot"></span>
            </div>
        </div>
    `;
    chatMessages.appendChild(indicatorDiv);
    return id;
}

// Remove Typing Indicator bubble
function removeTypingIndicator(id) {
    const el = document.getElementById(id);
    if (el) el.remove();
}

// Helper to extract clean header names from SQL select
function extractHeaders(sql) {
    if (!sql) return [];
    
    // Clean query newlines and tabs
    const cleaned = sql.replace(/\s+/g, ' ');
    
    // Match anything between SELECT and FROM
    const selectMatch = cleaned.match(/select\s+(.*?)\s+from/i);
    if (!selectMatch) return [];
    
    const selectClause = selectMatch[1];
    const headers = [];
    let current = "";
    let parenDepth = 0;
    
    // Parse commas, keeping function calls (e.g. COUNT(*)) intact
    for (let i = 0; i < selectClause.length; i++) {
        const char = selectClause[i];
        if (char === '(') parenDepth++;
        else if (char === ')') parenDepth--;
        
        if (char === ',' && parenDepth === 0) {
            headers.push(current.trim());
            current = "";
        } else {
            current += char;
        }
    }
    headers.push(current.trim());
    
    return headers.map(item => {
        // Resolve AS alias or field name
        const aliasMatch = item.match(/\s+as\s+(\w+)/i) || item.match(/\s+(\w+)$/);
        if (aliasMatch) {
            return aliasMatch[1].replace(/['"`]/g, '').trim().toUpperCase();
        }
        return item.replace(/['"`]/g, '').trim().toUpperCase();
    });
}

// Custom Regex SQL syntax highlighter
function highlightSQL(sql) {
    if (!sql) return "";
    
    // Escape HTML special characters
    let html = sql
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
    
    // Placeholders for strings to prevent double formatting
    const strings = [];
    html = html.replace(/('(?:''|[^'])*')/g, (match) => {
        strings.push(match);
        return `__SQL_STRING_${strings.length - 1}__`;
    });
    
    // Placeholders for numbers
    const numbers = [];
    html = html.replace(/\b(\d+)\b/g, (match) => {
        numbers.push(match);
        return `__SQL_NUMBER_${numbers.length - 1}__`;
    });
    
    // Highlight Keywords
    const keywords = [
        "SELECT", "FROM", "WHERE", "JOIN", "ON", "GROUP BY", "ORDER BY", "LIMIT",
        "AND", "OR", "COUNT", "AVG", "SUM", "MIN", "MAX", "AS", "DISTINCT", "BY", 
        "LEFT", "RIGHT", "INNER", "OUTER", "HAVING", "LIKE", "IN", "IS", "NULL", "NOT"
    ];
    
    keywords.forEach(kw => {
        const regex = new RegExp(`\\b(${kw})\\b`, "gi");
        html = html.replace(regex, '<span class="sql-keyword">$1</span>');
    });
    
    // Restore numbers with styling
    numbers.forEach((num, idx) => {
        html = html.replace(`__SQL_NUMBER_${idx}__`, `<span class="sql-number">${num}</span>`);
    });
    
    // Restore strings with styling
    strings.forEach((str, idx) => {
        html = html.replace(`__SQL_STRING_${idx}__`, `<span class="sql-string">${str}</span>`);
    });
    
    return html;
}

// Append Assistant Success Response bubble (SQL, Table, and Tokens)
function appendAssistantResponse(sqlQuery, queryResult, tokens, cached = false, summary = "", latencyMs = null, latencyBreakdown = null, model = "gpt-4o-mini", retries = 0, isExpertMatched = false, lineage = {}, estimatedCost = 0.0, questionText = "", retrievedTables = [], ragSavingsPct = 0.0, retrievedFewShots = [], scanBreakdown = [], optimizerAdvisories = [], rawPlan = "", genieMeta = {}) {
    const safeAssumptions = (genieMeta && genieMeta.assumptions) || [];
    const safeFollowups = (genieMeta && genieMeta.followups) || [];
    const safeResearchSteps = (genieMeta && genieMeta.research_steps) || [];
    const safeScanBreakdown = scanBreakdown || [];
    const safeOptimizerAdvisories = optimizerAdvisories || [];
    const safeRawPlan = rawPlan || "";
    const safeEstimatedCost = (estimatedCost !== null && estimatedCost !== undefined) ? parseFloat(estimatedCost) : 0.0;

    const time = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    const messageDiv = document.createElement("div");
    messageDiv.className = "message assistant";
    
    // Guess header column names from the query SQL
    const headers = extractHeaders(sqlQuery);
    
    // Create Table HTML
    let tableHtml = "";
    
    if (!queryResult || queryResult.length === 0 || (Array.isArray(queryResult) && queryResult.length === 0)) {
        tableHtml = `<div class="empty-results">No records found or empty query output.</div>`;
    } else if (typeof queryResult === "string") {
        // It's a raw string
        if (queryResult.includes("Cost violation") || queryResult.includes("Security violation")) {
            tableHtml = `<div class="error-bubble"><i class="fa-solid fa-triangle-exclamation"></i> <span>${queryResult}</span></div>`;
        } else {
            tableHtml = `<div class="empty-results">${queryResult}</div>`;
        }
    } else if (Array.isArray(queryResult)) {
        // List of tuples/lists or flat lists
        tableHtml = `<table class="result-table"><thead><tr>`;
        
        // Generate Headers dynamically
        const firstRow = queryResult[0];
        const colCount = Array.isArray(firstRow) ? firstRow.length : (typeof firstRow === 'object' && firstRow !== null ? Object.keys(firstRow).length : 1);
        
        for (let idx = 0; idx < colCount; idx++) {
            const hName = headers[idx] || `COLUMN_${idx + 1}`;
            tableHtml += `<th>${hName}</th>`;
        }
        tableHtml += `</tr></thead><tbody>`;
        
        // Helper to check and style masked/PII redacted fields with lock icons
        const formatCell = (cell) => {
            if (cell === null) return `<td><span class="null-value" style="color:var(--text-muted); font-size:0.8rem; font-style:italic;">NULL</span></td>`;
            const cellStr = String(cell);
            const isMasked = cellStr.includes("***") || cellStr.includes("****-") || cellStr === "[RESTRICTED]";
            if (isMasked) {
                return `<td style="color: var(--text-muted); font-style: italic; font-weight: 500;"><i class="fa-solid fa-lock" style="font-size:0.7rem; margin-right:5px; opacity:0.6; color: #a78bfa;"></i>${cell}</td>`;
            }
            return `<td>${cell}</td>`;
        };

        // Populate Rows
        queryResult.forEach(row => {
            tableHtml += `<tr>`;
            if (Array.isArray(row)) {
                row.forEach(cell => {
                    tableHtml += formatCell(cell);
                });
            } else if (typeof row === 'object' && row !== null) {
                Object.values(row).forEach(cell => {
                    tableHtml += formatCell(cell);
                });
            } else {
                tableHtml += formatCell(row);
            }
            tableHtml += `</tr>`;
        });

        
        tableHtml += `</tbody></table>`;
    }
    
    // Copy button handler logic
    const copyId = "copy-" + Date.now();
    
    messageDiv.innerHTML = `
        <div class="avatar">
            <i class="fa-solid fa-robot"></i>
        </div>
        <div class="message-content" style="flex: 1;">
            <div class="bubble" style="width: 100%;">
                <!-- Conversational Summary response -->
                ${summary ? `<div class="assistant-summary">${summary}</div>` : `<p>The query compiled and executed successfully. Here are the details:</p>`}
                
                <!-- SQL Statement Card -->
                <div class="sql-panel">
                    <div class="sql-panel-header">
                        <span><i class="fa-solid fa-code"></i>Generated SQL Statement</span>
                        <button class="copy-btn" id="${copyId}">
                            <i class="fa-regular fa-copy"></i> Copy
                        </button>
                    </div>
                    <pre><code>${highlightSQL(sqlQuery)}</code></pre>
                </div>
                
                <!-- Query Result Table -->
                <div class="result-table-wrapper">
                    <div style="display:flex; gap:8px; flex-wrap:wrap; margin-bottom:6px;">
                        ${(Array.isArray(queryResult) && queryResult.length > 0) ? `<button class="export-csv-btn" onclick="triggerCSVDownload(this)"><i class="fa-solid fa-download"></i> Export CSV</button>` : ""}
                        ${sqlQuery ? `<button class="export-csv-btn pin-kpi-btn" data-question="${encodeURIComponent(questionText || 'Pinned KPI')}" data-sql="${encodeURIComponent(sqlQuery)}" onclick="pinQueryAsKPI(this)"><i class="fa-solid fa-thumbtack"></i> Pin KPI</button>` : ""}
                        ${sqlQuery ? `<button class="export-csv-btn pin-dashboard-btn" data-question="${encodeURIComponent(questionText || 'Widget')}" data-sql="${encodeURIComponent(sqlQuery)}" data-result="${encodeURIComponent(JSON.stringify(Array.isArray(queryResult) ? queryResult.slice(0, 20) : []))}" onclick="pinToDashboardUI(this)"><i class="fa-solid fa-table-columns"></i> Pin to Dashboard</button>` : ""}
                        <button class="export-csv-btn export-brief-btn" data-question="${encodeURIComponent(questionText || 'Analysis')}" data-sql="${encodeURIComponent(sqlQuery || '')}" data-summary="${encodeURIComponent(summary || '')}" data-assumptions="${encodeURIComponent(JSON.stringify(safeAssumptions))}" data-steps="${encodeURIComponent(JSON.stringify(safeResearchSteps))}" onclick="exportExecutiveBrief(this)"><i class="fa-solid fa-file-lines"></i> Export Brief (.md)</button>
                    </div>
                    ${tableHtml}
                </div>
                
                <!-- Performance Metadata (Always Visible) -->
                <div class="query-meta-bar">
                    <span class="meta-item">
                        <i class="fa-regular fa-clock"></i> 
                        Latency: <strong>${latencyMs !== null ? parseFloat(latencyMs).toFixed(2) + ' ms' : 'N/A'}</strong>
                        <span class="info-tooltip" data-tooltip="Total round-trip latency. On cache miss, this includes schema reflection, LLM query generation, database execution, and result summarization. On cache hit, this measures fast cache retrieval.">
                            <i class="fa-solid fa-circle-info"></i>
                        </span>
                    </span>
                    <span class="meta-item">
                        <i class="fa-solid fa-microchip"></i> 
                        Model: <strong>${model}</strong>
                    </span>
                    ${retries > 0 
                        ? `<span class="meta-item retry-badge"><i class="fa-solid fa-arrows-spin"></i> Retries: <strong>${retries}</strong> (Self-Healed)</span>`
                        : `<span class="meta-item"><i class="fa-solid fa-check-double"></i> Retries: <strong>0</strong></span>`
                    }
                    <span class="meta-item cost-badge">
                        <i class="fa-solid fa-coins"></i> Cost Units: <strong>${safeEstimatedCost.toFixed(1)}</strong>
                    </span>
                    ${isExpertMatched 
                        ? `<span class="meta-item expert-badge"><i class="fa-solid fa-user-check"></i> Expert Approved</span>` 
                        : ''
                    }
                    ${cached ? `<span class="meta-item cache-badge"><i class="fa-solid fa-cloud-bolt"></i> Served from Cache</span>` : ''}
                    ${isChartable(queryResult) ? `
                    <button class="visualize-results-btn" onclick="openChartModal(JSON.parse(decodeURIComponent('${encodeURIComponent(JSON.stringify(queryResult))}')), '${encodeURIComponent(questionText)}', JSON.parse(decodeURIComponent('${encodeURIComponent(JSON.stringify(headers))}')))">
                        <i class="fa-solid fa-chart-line"></i> Visualize Results
                    </button>
                    ` : ''}
                    
                    <!-- RLHF Query Feedback Widget -->
                    <div class="feedback-widget" data-question="${encodeURIComponent(questionText)}" data-sql="${encodeURIComponent(sqlQuery)}">
                        <button class="feedback-btn upvote" title="Correct Query Output" onclick="handleFeedback(this, 1)"><i class="fa-solid fa-thumbs-up"></i></button>
                        <button class="feedback-btn downvote" title="Incorrect Query Output" onclick="handleFeedback(this, -1)"><i class="fa-solid fa-thumbs-down"></i></button>
                    </div>
                </div>

                <!-- Query Lineage Tree details -->
                <div class="lineage-tree-container">
                    <details class="lineage-details">
                        <summary class="lineage-summary">
                            <span><i class="fa-solid fa-network-wired"></i> View Query Execution Lineage</span>
                            <i class="fa-solid fa-chevron-down summary-arrow"></i>
                        </summary>
                        <div class="lineage-content">
                            ${renderLineageUI(lineage)}
                        </div>
                    </details>
                </div>

                <!-- Suggest SQL Correction (RLHF Feedback Loop) -->
                <div class="override-controls-container">
                    <details class="override-details">
                        <summary class="override-summary">
                            <span><i class="fa-solid fa-user-pen"></i> Suggest SQL Correction</span>
                            <i class="fa-solid fa-chevron-down summary-arrow"></i>
                        </summary>
                        <div class="override-form-container" style="padding-top: 10px;">
                            <div style="margin-bottom: 10px; display: flex; align-items: center; gap: 8px;">
                                <label style="font-size: 0.78rem; color: var(--text-secondary); font-weight: 500;">Target User Scope:</label>
                                <select class="override-username-select">
                                    <option value="global">Global (All Users)</option>
                                    <option value="admin_user_protected">admin_user_protected (Admin)</option>
                                    <option value="admin">admin (Default Admin)</option>
                                    <option value="doctor">doctor (Doctor)</option>
                                    <option value="researcher">researcher (Researcher)</option>
                                </select>
                            </div>
                            <textarea class="override-textarea" rows="3" placeholder="Enter corrected SQL query...">${sqlQuery}</textarea>
                            <div style="display:flex; justify-content:space-between; align-items:center; margin-top:8px;">
                                <button class="submit-override-btn" onclick="submitOverride(this, '${encodeURIComponent(questionText)}')">
                                    <i class="fa-solid fa-paper-plane"></i> Save Correction
                                </button>
                                <span class="override-status-msg" style="display: none; font-size: 0.8rem; font-weight: 500;"></span>
                            </div>
                        </div>
                    </details>
                </div>
                
                <!-- Token Usage & Latency Details -->
                ${tokens ? `
                <div class="token-details-container ${cached ? 'cached-hit' : ''}">
                    <details class="token-details" ${cached ? 'open' : ''}>
                        <summary>
                            <span class="summary-title">
                                ${cached 
                                    ? `<i class="fa-solid fa-cloud-bolt"></i> Token & Latency Details (Cache Hit!)` 
                                    : `<i class="fa-solid fa-bolt"></i> Token & Latency Details`
                                }
                            </span>
                            <i class="fa-solid fa-chevron-down summary-arrow"></i>
                        </summary>
                        <div class="token-stats" style="grid-template-columns: 1fr 1fr 1fr 1.2fr;">
                            <div class="stat-item">
                                <span class="stat-label">${cached ? 'Saved Input' : 'Input Tokens'}</span>
                                <span class="stat-value ${cached ? 'saved-highlight' : ''}">${tokens.input || '0'}</span>
                            </div>
                            <div class="stat-item">
                                <span class="stat-label">${cached ? 'Saved Output' : 'Output Tokens'}</span>
                                <span class="stat-value ${cached ? 'saved-highlight' : ''}">${tokens.output || '0'}</span>
                            </div>
                            <div class="stat-item total ${cached ? 'saved' : ''}">
                                <span class="stat-label">${cached ? 'Total Saved' : 'Total Tokens'}</span>
                                <span class="stat-value">${tokens.total || '0'}</span>
                            </div>
                            <div class="stat-item">
                                <span class="stat-label" style="color: #34d399; display: flex; align-items: center; gap: 4px;">
                                    RAG Savings
                                    <span class="info-tooltip" data-tooltip="Percentage reduction in prompt schema payload size achieved by retrieving only relevant schemas instead of the full database schema.">
                                        <i class="fa-solid fa-circle-info" style="font-size: 0.75rem; opacity: 0.8; cursor: help;"></i>
                                    </span>
                                </span>
                                <span class="stat-value" style="color: #34d399; font-weight: 700;">${ragSavingsPct ? parseFloat(ragSavingsPct).toFixed(1) + '%' : '0.0%'}</span>
                            </div>
                        </div>

                        <!-- How RAG Saves Cost Info Banner -->
                        <div class="rag-info-banner" style="background: rgba(16, 185, 129, 0.05); border: 1px dashed rgba(16, 185, 129, 0.25); border-radius: 6px; padding: 10px; margin: 10px 14px 0 14px; font-size: 0.8rem; line-height: 1.4; color: var(--text-secondary); display: flex; align-items: start; gap: 8px;">
                            <i class="fa-solid fa-leaf" style="color: #34d399; margin-top: 2px;"></i>
                            <div>
                                <strong>How Metadata RAG Saves Cost:</strong> 
                                Instead of loading the full schema of all tables (which can consume tens of thousands of tokens per query), the agent's <code>MetadataRAG</code> system uses semantic search to only retrieve the schema of relevant tables. This reduces the prompt size, saving <strong>${ragSavingsPct ? parseFloat(ragSavingsPct).toFixed(1) + '%' : '0.0%'}</strong> of the schema context size.
                                <a href="rag_flow.html" target="_blank" style="color: #60a5fa; text-decoration: underline; font-weight: 600; margin-left: 4px; display: inline-flex; align-items: center; gap: 2px;">
                                    View Detailed Flow <i class="fa-solid fa-arrow-up-right-from-square" style="font-size: 0.7rem;"></i>
                                </a>
                            </div>
                        </div>
                        
                        <div class="latency-info-row">
                            <i class="fa-regular fa-clock"></i>
                            <span>
                                Execution Latency: <strong>${latencyMs !== null ? parseFloat(latencyMs).toFixed(2) + ' ms' : 'N/A'}</strong>
                                <span class="info-tooltip" data-tooltip="Total round-trip latency. On cache miss, this includes schema reflection, LLM query generation, database execution, and result summarization. On cache hit, this measures fast cache retrieval.">
                                    <i class="fa-solid fa-circle-info"></i>
                                </span>
                            </span>
                        </div>

                        ${latencyBreakdown ? `
                        <div class="latency-breakdown-panel">
                            <h4>Stage Latency Breakdown</h4>
                            <div class="latency-stages-grid">
                                ${Object.entries(latencyBreakdown).map(([stage, ms]) => {
                                    if (ms === 0 && stage === 'cache') return '';
                                    if (ms === 0 && cached) return ''; // Hide db/llm breakdown on cache hit
                                    
                                    const labels = {
                                        cache: "Cache Retrieval",
                                        schema: "Schema Reflection",
                                        generation: "SQL Translation (LLM)",
                                        execution: "DB Query Execution",
                                        summarization: "Result Summarization"
                                    };
                                    const tooltips = {
                                        cache: "Time spent retrieving serialized responses from Redis or SQLite cache.",
                                        schema: "Time spent reflecting database tables and column schemas.",
                                        generation: "Time spent by LLM generating clean SQL queries from clinical inputs.",
                                        execution: "Time spent executing the generated query against SQLite/Databricks database engines.",
                                        summarization: "Time spent by LLM parsing query outcomes into a conversational narrative."
                                    };
                                    
                                    const label = labels[stage] || stage;
                                    const tooltip = tooltips[stage] || "";
                                    
                                    return `
                                    <div class="latency-stage-item">
                                        <span class="stage-label">
                                            ${label}
                                            <span class="info-tooltip" data-tooltip="${tooltip}">
                                                <i class="fa-solid fa-circle-info"></i>
                                            </span>
                                        </span>
                                        <span class="stage-value">${parseFloat(ms).toFixed(2)} ms</span>
                                    </div>
                                    `;
                                }).join('')}
                            </div>
                        </div>
                        ` : ''}

                        <div class="agent-metadata-panel">
                            <h4>Agent Execution Context</h4>
                            <div class="agent-meta-grid">
                                <div class="meta-detail-item">
                                    <span class="detail-label">AI Model Engine</span>
                                    <span class="detail-value"><strong>${model}</strong></span>
                                </div>
                                <div class="meta-detail-item">
                                    <span class="detail-label">Self-Healing Retries</span>
                                    <span class="detail-value ${retries > 0 ? 'healed-text' : ''}">
                                        <strong>${retries}</strong> ${retries > 0 ? '(Self-Healed SQL Syntax)' : '(Direct Compilation)'}
                                    </span>
                                </div>
                                ${retrievedTables && retrievedTables.length > 0 ? `
                                <div class="meta-detail-item" style="grid-column: span 2;">
                                    <span class="detail-label">RAG Schema Tables</span>
                                    <span class="rag-tables-wrapper">
                                        ${retrievedTables.map(t => `<span class="rag-table-badge"><i class="fa-solid fa-table"></i>${t}</span>`).join('')}
                                    </span>
                                </div>
                                ` : ''}
                                ${retrievedFewShots && retrievedFewShots.length > 0 ? `
                                <div class="meta-detail-item few-shot-examples-container" style="grid-column: span 2;">
                                    <span class="detail-label"><i class="fa-solid fa-lightbulb"></i> Retrieved Few-Shot Examples (RAG similarity match)</span>
                                    <div class="few-shot-examples-list">
                                        ${retrievedFewShots.map(fs => `
                                            <div class="few-shot-example-card">
                                                <div class="few-shot-header">
                                                    <span>Q: ${fs.question}</span>
                                                    <span class="few-shot-score"><i class="fa-solid fa-gauge-simple-high"></i> Similarity: ${(fs.score * 100).toFixed(1)}%</span>
                                                </div>
                                                <pre><code>${fs.sql}</code></pre>
                                            </div>
                                        `).join('')}
                                    </div>
                                </div>
                                ` : ''}
                            </div>
                        </div>

                        ${cached ? `
                        <div class="cache-saving-banner">
                            <i class="fa-solid fa-piggy-bank"></i>
                            <span>Cost Saved: <strong>100%</strong> (Fast response served from cache)</span>
                        </div>
                        ` : ''}
                    </details>
                </div>
                ` : ''}

                ${(safeScanBreakdown && safeScanBreakdown.length > 0) || (safeOptimizerAdvisories && safeOptimizerAdvisories.length > 0) || safeRawPlan ? `
                <div class="optimizer-details-container" style="margin-top: 10px;">
                    <details class="optimizer-details" style="background: rgba(30, 41, 59, 0.4); border: 1px solid rgba(255, 255, 255, 0.05); border-radius: 8px;">
                        <summary style="display: flex; justify-content: space-between; align-items: center; padding: 12px 14px; cursor: pointer; user-select: none; font-size: 0.85rem; font-weight: 600; color: var(--text-primary);">
                            <span class="summary-title" style="display: flex; align-items: center; gap: 8px;">
                                <i class="fa-solid fa-gauge-high" style="color: #38bdf8;"></i> Query Optimizer & Cost Analysis
                            </span>
                            <i class="fa-solid fa-chevron-down summary-arrow" style="font-size: 0.75rem; transition: transform 0.2s;"></i>
                        </summary>
                        <div class="optimizer-stats-content" style="padding: 0 14px 14px 14px;">
                            <!-- Scan Breakdown and Cumulative Scan Cost -->
                            <div style="margin-bottom: 12px; padding-top: 10px; border-top: 1px dashed rgba(255, 255, 255, 0.1);">
                                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
                                    <span style="font-size: 0.8rem; color: var(--text-secondary);"><i class="fa-solid fa-chart-line"></i> Cumulative Scan Cost:</span>
                                    <span style="font-size: 0.85rem; font-weight: 700; color: #f59e0b;">
                                        ${safeScanBreakdown.length > 0 ? safeScanBreakdown.reduce((sum, item) => sum + item.estimated_rows, 0) : 0} Rows Scanned
                                    </span>
                                </div>
                            </div>
                            
                            <!-- Table-by-table scans -->
                            ${safeScanBreakdown && safeScanBreakdown.length > 0 ? `
                            <div style="margin-bottom: 12px;">
                                <h4 style="margin: 0 0 6px 0; font-size: 0.75rem; text-transform: uppercase; color: var(--text-muted); letter-spacing: 0.05em;">Table Scan Breakdown</h4>
                                <div style="display: flex; flex-direction: column; gap: 6px;">
                                    ${safeScanBreakdown.map(item => `
                                        <div class="scan-item-card" style="display: flex; justify-content: space-between; align-items: center; background: rgba(255, 255, 255, 0.02); border: 1px solid rgba(255, 255, 255, 0.05); border-radius: 6px; padding: 8px 10px; font-size: 0.75rem;">
                                            <div style="display: flex; align-items: center; gap: 8px;">
                                                <i class="fa-solid fa-table" style="color: #60a5fa;"></i>
                                                <span style="font-family: monospace; font-weight: 600; color: var(--text-primary);">${item.table}</span>
                                                <span class="scan-type-badge ${item.type === 'Full Table Scan' ? 'scan-full' : 'scan-index'}" style="font-size: 0.7rem; padding: 2px 6px; border-radius: 4px; font-weight: 600; ${item.type === 'Full Table Scan' ? 'background: rgba(239, 68, 68, 0.15); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.3);' : 'background: rgba(16, 185, 129, 0.15); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.3);'}">${item.type}</span>
                                            </div>
                                            <span style="font-weight: 600; color: var(--text-secondary);">${item.estimated_rows} rows</span>
                                        </div>
                                    `).join('')}
                                </div>
                            </div>
                            ` : `<div style="font-size:0.75rem; color: var(--text-muted); font-style:italic; margin-bottom: 12px;">No table scan operations found.</div>`}

                            <!-- Missing Index Warnings / Advisories -->
                            ${safeOptimizerAdvisories && safeOptimizerAdvisories.length > 0 ? `
                            <div style="margin-bottom: 12px;">
                                <h4 style="margin: 0 0 6px 0; font-size: 0.75rem; text-transform: uppercase; color: var(--text-muted); letter-spacing: 0.05em; display: flex; align-items: center; gap: 4px;"><i class="fa-solid fa-triangle-exclamation" style="color: #f59e0b;"></i> Missing Index Optimizer Suggestions</h4>
                                <div style="display: flex; flex-direction: column; gap: 8px;">
                                    ${safeOptimizerAdvisories.map(adv => `
                                        <div class="advisory-card" style="background: rgba(245, 158, 11, 0.04); border: 1px solid rgba(245, 158, 11, 0.15); border-radius: 6px; padding: 10px; font-size: 0.75rem;">
                                            <div style="font-weight: 600; color: #f3f4f6; margin-bottom: 4px;">Index Advisory on table <code style="color: #f59e0b; font-family: monospace;">${adv.table}</code>:</div>
                                            <div style="color: var(--text-secondary); margin-bottom: 6px; line-height: 1.3;">${adv.reason}</div>
                                            <div style="background: rgba(0, 0, 0, 0.3); padding: 6px 8px; border-radius: 4px; font-family: monospace; color: #60a5fa; border: 1px solid rgba(255, 255, 255, 0.05); display: flex; justify-content: space-between; align-items: center;">
                                                <code>${adv.suggestion}</code>
                                                <button class="copy-advisory-btn" onclick="navigator.clipboard.writeText('${adv.suggestion.replace(/'/g, "\\'") }'); alert('Copied index recommendation!');" style="background:none; border:none; color:var(--text-muted); cursor:pointer; font-size: 0.75rem;"><i class="fa-regular fa-copy"></i></button>
                                            </div>
                                        </div>
                                    `).join('')}
                                </div>
                            </div>
                            ` : ''}

                            <!-- Raw Execution Plan -->
                            ${safeRawPlan ? `
                            <div>
                                <h4 style="margin: 0 0 6px 0; font-size: 0.75rem; text-transform: uppercase; color: var(--text-muted); letter-spacing: 0.05em;">Raw SQL EXPLAIN Plan</h4>
                                <pre class="raw-plan-box" style="margin: 0; background: rgba(0, 0, 0, 0.3); padding: 8px 10px; border-radius: 6px; border: 1px solid rgba(255, 255, 255, 0.05); overflow-x: auto; font-family: monospace; font-size: 0.7rem; color: #9ca3af; white-space: pre-wrap; line-height: 1.4;"><code>${safeRawPlan}</code></pre>
                            </div>
                            ` : ''}
                        </div>
                    </details>
                </div>
                ` : ''}

                ${safeAssumptions.length > 0 ? `
                <div class="assumptions-box">
                    <div style="font-weight: 600; color: #34d399; margin-bottom: 4px;">
                        <i class="fa-solid fa-lightbulb" style="margin-right: 5px;"></i>How I interpreted this
                    </div>
                    <div>
                        ${safeAssumptions.map(a => `<span class="assumption-pill">${a}</span>`).join('')}
                    </div>
                </div>
                ` : ''}

                ${safeResearchSteps.length > 0 ? `
                <details class="deep-research-steps" open style="margin-top: 10px; background: rgba(139, 92, 246, 0.08); border: 1px solid rgba(139, 92, 246, 0.25); border-radius: 8px; padding: 8px 12px;">
                    <summary style="cursor: pointer; font-weight: 600; font-size: 0.8rem; color: #c4b5fd;">
                        <i class="fa-solid fa-microscope" style="margin-right: 6px;"></i>Deep Analysis Steps (${safeResearchSteps.length})
                    </summary>
                    <div style="margin-top: 8px; display: flex; flex-direction: column; gap: 6px;">
                        ${safeResearchSteps.map(s => `
                            <div style="background: rgba(0,0,0,0.2); padding: 6px 10px; border-radius: 6px; font-size: 0.76rem;">
                                <div style="font-weight: 600; color: #a78bfa;">Step ${s.step}: ${s.title}</div>
                                <div style="color: var(--text-secondary); margin: 2px 0;">${s.summary || ''}</div>
                                ${s.sql ? `<code style="font-size: 0.7rem; color: #93c5fd;">${s.sql}</code>` : ''}
                            </div>
                        `).join('')}
                    </div>
                </details>
                ` : ''}

                ${safeFollowups.length > 0 ? `
                <div class="followup-section" style="margin-top: 10px;">
                    <div style="font-size: 0.74rem; color: var(--text-muted); margin-bottom: 4px;">
                        <i class="fa-solid fa-wand-magic-sparkles" style="margin-right: 4px; color: #60a5fa;"></i>Suggested follow-ups:
                    </div>
                    <div class="followup-chips">
                        ${safeFollowups.map(fq => `<button type="button" class="followup-chip" onclick="submitQuestion('${fq.replace(/'/g, "\\'")}', { skip_clarification: true })">${fq}</button>`).join('')}
                    </div>
                </div>
                ` : ''}
            </div>
            <span class="msg-time">${time}</span>
        </div>
    `;
    
    chatMessages.appendChild(messageDiv);
    
    // Attach copy button action
    document.getElementById(copyId).addEventListener("click", () => {
        navigator.clipboard.writeText(sqlQuery).then(() => {
            const btn = document.getElementById(copyId);
            btn.innerHTML = `<i class="fa-solid fa-check" style="color: var(--success);"></i> Copied!`;
            setTimeout(() => {
                btn.innerHTML = `<i class="fa-regular fa-copy"></i> Copy`;
            }, 2000);
        });
    });
}

// Append Assistant Error Bubble
function appendAssistantError(errorMsg) {
    const time = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    const messageDiv = document.createElement("div");
    messageDiv.className = "message assistant";
    
    messageDiv.innerHTML = `
        <div class="avatar">
            <i class="fa-solid fa-robot"></i>
        </div>
        <div class="message-content">
            <div class="bubble">
                <p>I encountered an error while executing your request.</p>
                <div class="error-bubble">
                    <i class="fa-solid fa-triangle-exclamation"></i>
                    <span>${errorMsg}</span>
                </div>
            </div>
            <span class="msg-time">${time}</span>
        </div>
    `;
    chatMessages.appendChild(messageDiv);
}

// Scroll to bottom of chat container
function scrollToBottom() {
    chatMessages.scrollTop = chatMessages.scrollHeight;
}

// =====================================================================
// THEME SWITCHER LOGIC
// =====================================================================
const themeToggleBtn = document.getElementById("theme-toggle-btn");
const savedTheme = localStorage.getItem("theme") || "dark";

// Apply current stored theme
if (savedTheme === "light") {
    document.body.setAttribute("data-theme", "light");
    updateThemeIcon("light");
} else {
    document.body.setAttribute("data-theme", "dark");
    updateThemeIcon("dark");
}

// Toggle click handler
themeToggleBtn.addEventListener("click", () => {
    const currentTheme = document.body.getAttribute("data-theme");
    const nextTheme = currentTheme === "light" ? "dark" : "light";
    
    document.body.setAttribute("data-theme", nextTheme);
    localStorage.setItem("theme", nextTheme);
    updateThemeIcon(nextTheme);
    
    // Re-render query chart if active to apply new theme text/grid colors
    if (typeof renderQueryChart === "function" && currentChartInstance) {
        renderQueryChart();
    }
});

function updateThemeIcon(theme) {
    const icon = themeToggleBtn.querySelector("i");
    if (theme === "light") {
        icon.className = "fa-solid fa-moon";
    } else {
        icon.className = "fa-solid fa-sun";
    }
}

// =====================================================================
// SECURE LOGIN FORM HANDLER
// =====================================================================
const loginOverlay = document.getElementById("login-overlay");
const loginForm = document.getElementById("login-form");
const loginUsernameInput = document.getElementById("login-username");
const loginPasswordInput = document.getElementById("login-password");
const loginError = document.getElementById("login-error");
const loginErrorText = document.getElementById("login-error-text");

if (loginForm) {
    loginForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const username = loginUsernameInput.value.trim();
        const password = loginPasswordInput.value.trim();
        
        // Clear previous errors
        loginError.style.display = "none";
        
        try {
            const response = await fetch(`${API_BASE}/auth/token`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ username, password })
            });
            
            if (!response.ok) {
                const errData = await response.json();
                throw new Error(errData.detail || "Incorrect username or password.");
            }
            
            const data = await response.json();
            localStorage.setItem("access_token", data.access_token);
            updateAuthUI();
            
            // Hide overlay and reset inputs
            loginOverlay.style.display = "none";
            loginUsernameInput.value = "";
            loginPasswordInput.value = "";
            
            // Re-fetch schema metadata now that we are authorized
            fetchSchemaMetadata();
        } catch (error) {
            console.error("Login failed:", error);
            loginErrorText.textContent = error.message;
            loginError.style.display = "flex";
        }
    });
}

// =====================================================================
// LINEAGE TREE & OVERRIDE FORM HELPERS
// =====================================================================
function renderLineageUI(lineage) {
    if (!lineage || !lineage.tables || lineage.tables.length === 0) {
        return `<div class="empty-lineage">No lineage details available for this query.</div>`;
    }
    
    let html = `<div class="lineage-flow">`;
    
    // 1. Tables Section
    html += `
        <div class="lineage-section">
            <span class="section-title"><i class="fa-solid fa-table"></i> Source Tables</span>
            <div class="lineage-items">
                ${lineage.tables.map(t => `<span class="lineage-badge table-node">${t}</span>`).join('')}
            </div>
        </div>
    `;
    
    // 2. Joins Section
    if (lineage.joins && lineage.joins.length > 0) {
        html += `
            <div class="lineage-section">
                <span class="section-title"><i class="fa-solid fa-link"></i> Join Conditions</span>
                <div class="lineage-items">
                    ${lineage.joins.map(j => `
                        <div class="lineage-join-item" style="display:flex; align-items:center; gap:6px; margin-bottom:4px;">
                            <span class="lineage-badge table-node" style="opacity:0.8;">${j.table}</span>
                            <span class="join-operator"><i class="fa-solid fa-arrow-right-arrow-left"></i></span>
                            <span class="lineage-badge join-condition">${j.condition}</span>
                        </div>
                    `).join('')}
                </div>
            </div>
        `;
    }
    
    // 3. Filters Section
    if (lineage.filters && lineage.filters.length > 0) {
        html += `
            <div class="lineage-section">
                <span class="section-title"><i class="fa-solid fa-filter"></i> Filters Applied</span>
                <div class="lineage-items">
                    ${lineage.filters.map(f => `<span class="lineage-badge filter-node">${f}</span>`).join('')}
                </div>
            </div>
        `;
    }
    
    // 4. Columns Section
    if (lineage.columns && lineage.columns.length > 0) {
        html += `
            <div class="lineage-section">
                <span class="section-title"><i class="fa-solid fa-list-columns"></i> Columns Projected</span>
                <div class="lineage-items">
                    ${lineage.columns.map(c => `<span class="lineage-badge column-node">${c}</span>`).join('')}
                </div>
            </div>
        `;
    }
    
    html += `</div>`;
    return html;
}

async function submitOverride(btnEl, encodedQuestion) {
    const question = decodeURIComponent(encodedQuestion);
    const container = btnEl.closest(".override-form-container");
    const textarea = container.querySelector(".override-textarea");
    const corrected_sql = textarea.value.trim();
    const statusMsg = container.querySelector(".override-status-msg");
    
    const selectEl = container.querySelector(".override-username-select");
    const username = selectEl ? selectEl.value : "global";
    
    if (!corrected_sql) return;
    
    statusMsg.style.display = "inline";
    statusMsg.style.color = "var(--text-secondary)";
    statusMsg.textContent = "Saving override...";
    
    try {
        const response = await fetch(`${API_BASE}/expert-override`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                ...getAuthHeaders()
            },
            body: JSON.stringify({ question, corrected_sql, username })
        });
        
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }
        
        statusMsg.style.color = "#4ADE80"; // Bright success green
        statusMsg.textContent = `Override saved successfully for ${username}! Run the query again to test.`;
        
        textarea.disabled = true;
        btnEl.disabled = true;
        if (selectEl) selectEl.disabled = true;
    } catch (err) {
        console.error("Failed to submit expert override:", err);
        statusMsg.style.color = "#FCA5A5"; // error red
        statusMsg.textContent = "Failed to save override. Verify authorization.";
    }
}

// =====================================================================
// COLLAPSIBLE SIDEBAR LOGIC
// =====================================================================
const appContainer = document.getElementById("app-container");
const toggleSidebarCollapseBtn = document.getElementById("toggle-sidebar-collapse");
const toggleSidebarExpandBtn = document.getElementById("toggle-sidebar-expand");

function initSidebarCollapse() {
    const sidebarState = localStorage.getItem("sidebar_state") || "expanded";
    if (sidebarState === "collapsed") {
        if (appContainer) appContainer.classList.add("sidebar-collapsed");
        if (toggleSidebarExpandBtn) toggleSidebarExpandBtn.style.display = "inline-flex";
    } else {
        if (appContainer) appContainer.classList.remove("sidebar-collapsed");
        if (toggleSidebarExpandBtn) toggleSidebarExpandBtn.style.display = "none";
    }
}

if (toggleSidebarCollapseBtn) {
    toggleSidebarCollapseBtn.addEventListener("click", () => {
        if (appContainer) appContainer.classList.add("sidebar-collapsed");
        if (toggleSidebarExpandBtn) toggleSidebarExpandBtn.style.display = "inline-flex";
        localStorage.setItem("sidebar_state", "collapsed");
    });
}

if (toggleSidebarExpandBtn) {
    toggleSidebarExpandBtn.addEventListener("click", () => {
        if (appContainer) appContainer.classList.remove("sidebar-collapsed");
        if (toggleSidebarExpandBtn) toggleSidebarExpandBtn.style.display = "none";
        localStorage.setItem("sidebar_state", "expanded");
    });
}

// =====================================================================
// JWT & COMPLIANCE AUTH DECORATOR LOGIC
// =====================================================================
function parseJwt(token) {
    try {
        const base64Url = token.split('.')[1];
        const base64 = base64Url.replace(/-/g, '+').replace(/_/g, '/');
        const jsonPayload = decodeURIComponent(window.atob(base64).split('').map(function(c) {
            return '%' + ('00' + c.charCodeAt(0).toString(16)).slice(-2);
        }).join(''));
        return JSON.parse(jsonPayload);
    } catch (e) {
        return null;
    }
}

function updateAuthUI() {
    const token = localStorage.getItem("access_token");
    const badgeEl = document.getElementById("user-role-badge");
    const roleTextEl = document.getElementById("user-role-text");
    const logoutEl = document.getElementById("logout-btn");
    const settingsEl = document.getElementById("settings-toggle-btn");
    
    if (token) {
        const payload = parseJwt(token);
        if (payload && payload.role) {
            if (badgeEl) badgeEl.style.display = "inline-flex";
            if (logoutEl) logoutEl.style.display = "inline-flex";
            if (settingsEl) {
                settingsEl.style.display = payload.role === "admin" ? "inline-flex" : "none";
            }
            
            const roleName = payload.role.charAt(0).toUpperCase() + payload.role.slice(1);
            if (roleTextEl) roleTextEl.textContent = roleName;
            
            if (badgeEl) {
                if (payload.role === "admin") {
                    badgeEl.style.background = "rgba(239, 68, 68, 0.15)";
                    badgeEl.style.borderColor = "rgba(239, 68, 68, 0.4)";
                    badgeEl.style.color = "#FCA5A5";
                } else if (payload.role === "doctor") {
                    badgeEl.style.background = "rgba(59, 130, 246, 0.15)";
                    badgeEl.style.borderColor = "rgba(59, 130, 246, 0.4)";
                    badgeEl.style.color = "#93C5FD";
                } else {
                    badgeEl.style.background = "rgba(16, 185, 129, 0.15)";
                    badgeEl.style.borderColor = "rgba(16, 185, 129, 0.4)";
                    badgeEl.style.color = "#A7F3D0";
                }
            }
        }
    } else {
        if (badgeEl) badgeEl.style.display = "none";
        if (logoutEl) logoutEl.style.display = "none";
        if (settingsEl) settingsEl.style.display = "none";
    }
}


function initLogout() {
    const logoutBtn = document.getElementById("logout-btn");
    if (logoutBtn) {
        logoutBtn.addEventListener("click", () => {
            localStorage.removeItem("access_token");
            window.location.reload();
        });
    }
}


// =====================================================================
// SEMANTIC CONFIGURATOR DRAWER CONTROLLER
// =====================================================================
let activeConfig = null;
let dbMetadata = {};

const settingsOverlay = document.getElementById("settings-overlay");
const settingsToggleBtn = document.getElementById("settings-toggle-btn");
const closeSettingsBtn = document.getElementById("close-settings-btn");
const saveSettingsBtn = document.getElementById("save-settings-btn");
const settingsStatusMsg = document.getElementById("settings-status-msg");
let settingsStatusTimeout = null;

function showSettingsStatus(htmlContent, color = "var(--text-secondary)", autoHideMs = 0) {
    if (settingsStatusTimeout) {
        clearTimeout(settingsStatusTimeout);
        settingsStatusTimeout = null;
    }
    if (settingsStatusMsg) {
        settingsStatusMsg.style.display = "inline";
        settingsStatusMsg.style.color = color;
        settingsStatusMsg.innerHTML = htmlContent;
        if (autoHideMs > 0) {
            settingsStatusTimeout = setTimeout(() => {
                settingsStatusMsg.style.display = "none";
            }, autoHideMs);
        }
    }
}

// Initialize Settings toggle events
if (settingsToggleBtn) {
    settingsToggleBtn.addEventListener("click", () => {
        openSettingsDrawer();
    });
}

if (closeSettingsBtn) {
    closeSettingsBtn.addEventListener("click", () => {
        settingsOverlay.style.display = "none";
    });
}

// Close drawer if clicking outer overlay boundary
if (settingsOverlay) {
    settingsOverlay.addEventListener("click", (e) => {
        if (e.target === settingsOverlay) {
            settingsOverlay.style.display = "none";
        }
    });
}

// Initialize Configurator Tabs Switching
const tabButtons = document.querySelectorAll(".settings-tab-btn");
tabButtons.forEach(btn => {
    btn.addEventListener("click", () => {
        tabButtons.forEach(b => b.classList.remove("active"));
        btn.classList.add("active");
        
        const tabId = btn.getAttribute("data-tab");
        const tabContents = document.querySelectorAll(".settings-tab-content");
        tabContents.forEach(content => {
            content.classList.remove("active");
            if (content.id === tabId) {
                content.classList.add("active");
            }
        });
    });
});

async function openSettingsDrawer() {
    settingsOverlay.style.display = "flex";
    if (settingsStatusTimeout) {
        clearTimeout(settingsStatusTimeout);
        settingsStatusTimeout = null;
    }
    if (settingsStatusMsg) settingsStatusMsg.style.display = "none";
    
    // Clear dynamic containers with a loader indicator
    document.getElementById("entities-list").innerHTML = `<div style="text-align:center; padding:32px; color:var(--text-secondary);"><i class="fa-solid fa-spinner fa-spin fa-lg"></i> Loading configurations...</div>`;
    document.getElementById("relationships-list").innerHTML = "";
    document.getElementById("metrics-list").innerHTML = "";
    document.getElementById("policies-container").innerHTML = "";
    document.getElementById("groups-list-container").innerHTML = "";

    try {
        const response = await fetch(`${API_BASE}/config/semantic-layer`, {
            headers: getAuthHeaders()
        });
        
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }
        
        const data = await response.json();
        if (data.success) {
            activeConfig = data.config;
            dbMetadata = data.db_metadata;
            
            renderEntities(activeConfig.entities);
            renderRelationships(activeConfig.relationships);
            renderMetrics(activeConfig.metrics);
            renderPolicies(activeConfig.security_policies);
            renderBypassGroups(activeConfig.security_policies);
        } else {
            alert("Failed to retrieve configurator configurations: " + (data.error || "Unknown error"));
        }
    } catch (err) {
        console.error("Failed to load settings:", err);
        document.getElementById("entities-list").innerHTML = `<div style="color:var(--error); padding:16px; text-align:center;"><i class="fa-solid fa-triangle-exclamation"></i> Error: ${err.message}. Admin authorization required.</div>`;
    }
}

// Helper to populate select dropdowns with tables list
function getTableOptionsHTML(selectedTable = "") {
    let html = `<option value="">-- Select Table --</option>`;
    Object.keys(dbMetadata).forEach(tbl => {
        html += `<option value="${tbl}" ${tbl === selectedTable ? "selected" : ""}>${tbl}</option>`;
    });
    return html;
}

// Helper to populate select dropdowns with columns list of a specific table
function getColumnOptionsHTML(tableName, selectedColumn = "") {
    let html = `<option value="">-- Select Column --</option>`;
    let found = false;
    if (tableName && dbMetadata[tableName]) {
        dbMetadata[tableName].forEach(col => {
            const isSel = col === selectedColumn;
            if (isSel) found = true;
            html += `<option value="${col}" ${isSel ? "selected" : ""}>${col}</option>`;
        });
    }
    if (selectedColumn && !found) {
        html += `<option value="${selectedColumn}" selected>${selectedColumn} (inherited/joined)</option>`;
    }
    return html;
}

// Helper to populate select dropdowns with entities list
function getEntityOptionsHTML(selectedEntity = "") {
    let html = `<option value="">-- Select Entity --</option>`;
    let found = false;
    if (activeConfig && activeConfig.entities) {
        Object.keys(activeConfig.entities).forEach(ent => {
            const isSel = ent === selectedEntity;
            if (isSel) found = true;
            html += `<option value="${ent}" ${isSel ? "selected" : ""}>${ent}</option>`;
        });
    }
    if (selectedEntity && !found) {
        html += `<option value="${selectedEntity}" selected>${selectedEntity}</option>`;
    }
    return html;
}


// ---------------------------------------------------------------------
// 1. ENTITIES TAB MAPPINGS
// ---------------------------------------------------------------------
function renderEntities(entities) {
    const listEl = document.getElementById("entities-list");
    listEl.innerHTML = "";
    
    Object.entries(entities).forEach(([entName, entVal]) => {
        createEntityCard(entName, entVal);
    });
}

function createEntityCard(name = "", data = { table_name: "", primary_key: "", description: "", fields: {} }) {
    const listEl = document.getElementById("entities-list");
    const cardId = "ent-card-" + Date.now() + Math.random().toString(36).substr(2, 5);
    
    const card = document.createElement("div");
    card.className = "config-card entity-card";
    card.id = cardId;
    
    card.innerHTML = `
        <div class="config-card-header">
            <div class="form-group" style="flex: 1; margin-right: 12px;">
                <input type="text" class="form-input entity-logical-name" placeholder="Entity Name (e.g. Patient)" value="${name}" style="font-weight: 600; font-size: 0.95rem; border-color: rgba(255,255,255,0.1);" />
            </div>
            <button class="delete-card-btn" title="Delete Entity" onclick="this.closest('.config-card').remove();"><i class="fa-solid fa-trash-can"></i></button>
        </div>
        <div class="form-grid">
            <div class="form-group">
                <label>Physical Database Table</label>
                <select class="form-select entity-table-select">
                    ${getTableOptionsHTML(data.table_name)}
                </select>
            </div>
            <div class="form-group">
                <label>Primary Key</label>
                <select class="form-select entity-pk-select">
                    ${getColumnOptionsHTML(data.table_name, data.primary_key)}
                </select>
            </div>
            <div class="form-group full-width">
                <label>Description</label>
                <textarea class="form-textarea entity-description" rows="2" placeholder="Describe this entity...">${data.description || ""}</textarea>
            </div>
        </div>
        
        <div class="fields-editor">
            <div class="fields-editor-header">
                <span>Field Mappings (Logical -> Physical)</span>
                <button class="action-btn" style="padding: 2px 6px; font-size: 0.7rem;" onclick="addFieldRow('${cardId}')"><i class="fa-solid fa-plus"></i> Add Field</button>
            </div>
            <div class="fields-rows-container">
                <!-- Field mappings added here -->
            </div>
        </div>
    `;
    
    listEl.appendChild(card);
    
    // Wire table select trigger to reload columns drop-downs
    const tblSelect = card.querySelector(".entity-table-select");
    const pkSelect = card.querySelector(".entity-pk-select");
    
    tblSelect.addEventListener("change", () => {
        const tbl = tblSelect.value;
        pkSelect.innerHTML = getColumnOptionsHTML(tbl);
        
        // Update all fields rows column selectors for this entity card
        const colSelects = card.querySelectorAll(".field-column-select");
        colSelects.forEach(sel => {
            const currentVal = sel.value;
            sel.innerHTML = getColumnOptionsHTML(tbl, currentVal);
        });
    });
    
    // Add existing field rows
    Object.entries(data.fields).forEach(([fKey, fVal]) => {
        let colName = fVal;
        let classification = "none";
        if (typeof fVal === "object" && fVal !== null) {
            colName = fVal.column_name;
            classification = fVal.classification || "none";
        }
        addFieldRow(cardId, fKey, colName, classification);
    });
}

function addFieldRow(cardId, logicalName = "", columnName = "", classification = "none") {
    const card = document.getElementById(cardId);
    const container = card.querySelector(".fields-rows-container");
    const tbl = card.querySelector(".entity-table-select").value;
    
    const row = document.createElement("div");
    row.className = "field-mapping-row";
    row.style.marginTop = "6px";
    
    row.innerHTML = `
        <input type="text" class="form-input field-logical-key" placeholder="logical_key" value="${logicalName}" style="font-size:0.8rem; padding: 6px 10px;" />
        <select class="form-select field-column-select" style="font-size:0.8rem; padding: 6px 10px;">
            ${getColumnOptionsHTML(tbl, columnName)}
        </select>
        <select class="form-select field-classification-select" style="font-size:0.8rem; padding: 6px 10px;">
            <option value="none" ${classification === "none" ? "selected" : ""}>unclassified</option>
            <option value="pii_name" ${classification === "pii_name" ? "selected" : ""}>pii_name</option>
            <option value="pii_dob" ${classification === "pii_dob" ? "selected" : ""}>pii_dob</option>
            <option value="pii_phone" ${classification === "pii_phone" ? "selected" : ""}>pii_phone</option>
            <option value="pii_email" ${classification === "pii_email" ? "selected" : ""}>pii_email</option>
            <option value="financial" ${classification === "financial" ? "selected" : ""}>financial</option>
        </select>
        <button class="remove-field-btn" onclick="this.closest('.field-mapping-row').remove();" title="Remove Field"><i class="fa-solid fa-xmark"></i></button>
    `;
    
    container.appendChild(row);
}

// Add Entity button handler
const addEntityBtn = document.getElementById("add-entity-btn");
if (addEntityBtn) {
    addEntityBtn.addEventListener("click", () => {
        createEntityCard();
    });
}

// ---------------------------------------------------------------------
// 2. RELATIONSHIPS TAB JOINS
// ---------------------------------------------------------------------
function renderRelationships(relationships) {
    const listEl = document.getElementById("relationships-list");
    listEl.innerHTML = "";
    relationships.forEach(rel => {
        createRelationshipCard(rel);
    });
}

function createRelationshipCard(rel = { from_entity: "", to_entity: "", join_keys: { from_key: "", to_key: "" }, join_type: "many_to_one" }) {
    const listEl = document.getElementById("relationships-list");
    const card = document.createElement("div");
    card.className = "config-card relationship-card";
    
    card.innerHTML = `
        <div class="config-card-header">
            <span style="font-size: 0.85rem; font-weight: 600; color:var(--text-secondary);"><i class="fa-solid fa-link"></i> Table Join Condition</span>
            <button class="delete-card-btn" title="Delete Join" onclick="this.closest('.config-card').remove();"><i class="fa-solid fa-trash-can"></i></button>
        </div>
        <div class="form-grid">
            <div class="form-group">
                <label>From Entity</label>
                <select class="form-select rel-from-entity">
                    ${getEntityOptionsHTML(rel.from_entity)}
                </select>
            </div>
            <div class="form-group">
                <label>To Entity</label>
                <select class="form-select rel-to-entity">
                    ${getEntityOptionsHTML(rel.to_entity)}
                </select>
            </div>
            <div class="form-group">
                <label>From Join Key</label>
                <select class="form-select rel-from-key">
                    <!-- Loaded dynamically -->
                </select>
            </div>
            <div class="form-group">
                <label>To Join Key</label>
                <select class="form-select rel-to-key">
                    <!-- Loaded dynamically -->
                </select>
            </div>
        </div>
    `;
    
    listEl.appendChild(card);
    
    // Select Elements referencing inputs
    const fromEntSelect = card.querySelector(".rel-from-entity");
    const toEntSelect = card.querySelector(".rel-to-entity");
    const fromKeySelect = card.querySelector(".rel-from-key");
    const toKeySelect = card.querySelector(".rel-to-key");
    
    // Sync columns dropdowns on entities change
    const syncJoinKeys = (selectEl, keySelectEl, selectedKey = "") => {
        const entName = selectEl.value;
        const entityDetails = getActiveEntityFormValues(entName);
        const tbl = entityDetails ? entityDetails.table_name : "";
        keySelectEl.innerHTML = getColumnOptionsHTML(tbl, selectedKey);
    };
    
    // Wire change listeners
    fromEntSelect.addEventListener("change", () => syncJoinKeys(fromEntSelect, fromKeySelect));
    toEntSelect.addEventListener("change", () => syncJoinKeys(toEntSelect, toKeySelect));
    
    // Initial sync
    syncJoinKeys(fromEntSelect, fromKeySelect, rel.join_keys.from_key);
    syncJoinKeys(toEntSelect, toKeySelect, rel.join_keys.to_key);
}

// Collects helper to inspect current entity card values since they might not be saved in global state yet
function getActiveEntityFormValues(entityName) {
    const cards = document.querySelectorAll(".entity-card");
    for (let card of cards) {
        const nameVal = card.querySelector(".entity-logical-name").value.trim();
        if (nameVal.toLowerCase() === entityName.toLowerCase()) {
            return {
                table_name: card.querySelector(".entity-table-select").value
            };
        }
    }
    // Fallback to activeConfig if not in DOM yet
    if (activeConfig && activeConfig.entities[entityName]) {
        return activeConfig.entities[entityName];
    }
    return null;
}

// Add Join button handler
const addRelationshipBtn = document.getElementById("add-relationship-btn");
if (addRelationshipBtn) {
    addRelationshipBtn.addEventListener("click", () => {
        createRelationshipCard();
    });
}

// ---------------------------------------------------------------------
// 3. METRICS TAB PREDEFINED METRICS
// ---------------------------------------------------------------------
function renderMetrics(metrics) {
    const listEl = document.getElementById("metrics-list");
    listEl.innerHTML = "";
    Object.entries(metrics).forEach(([mName, mDetails]) => {
        createMetricCard(mName, mDetails);
    });
}

function createMetricCard(name = "", details = { description: "", formula: "" }) {
    const listEl = document.getElementById("metrics-list");
    const card = document.createElement("div");
    card.className = "config-card metric-card";
    
    card.innerHTML = `
        <div class="config-card-header">
            <div class="form-group" style="flex:1; margin-right:12px;">
                <input type="text" class="form-input metric-name" placeholder="Metric Name (e.g. Total Billings)" value="${name}" style="font-weight: 600; font-size: 0.9rem;" />
            </div>
            <button class="delete-card-btn" title="Delete Metric" onclick="this.closest('.config-card').remove();"><i class="fa-solid fa-trash-can"></i></button>
        </div>
        <div class="form-grid">
            <div class="form-group full-width">
                <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">
                    <label style="margin-bottom:0;">Metric Formula / SQL Query</label>
                    <div style="display:flex; align-items:center; gap:8px;">
                        <span class="test-feedback-msg" style="font-size:0.75rem; font-weight:500; display:none;"></span>
                        <button class="action-btn test-metric-btn" style="font-size:0.75rem; padding:3px 8px; border-radius:4px; background:rgba(167, 139, 250, 0.15); border-color:rgba(167, 139, 250, 0.3); color:#c084fc;">
                            <i class="fa-solid fa-play"></i> Test Formula
                        </button>
                    </div>
                </div>
                <textarea class="form-textarea metric-formula" rows="2" style="font-family:'Fira Code', monospace; font-size:0.8rem; margin-top:2px;" placeholder="e.g. SELECT SUM(total_charges) FROM encounters">${details.formula || ""}</textarea>
            </div>
            <div class="form-group full-width">
                <label>Description</label>
                <input type="text" class="form-input metric-description" placeholder="Describe the calculation..." value="${details.description || ""}" />
            </div>
        </div>
    `;
    
    listEl.appendChild(card);

    const testBtn = card.querySelector(".test-metric-btn");
    const feedbackMsg = card.querySelector(".test-feedback-msg");
    const formulaTextarea = card.querySelector(".metric-formula");
    
    testBtn.addEventListener("click", async () => {
        const formula = formulaTextarea.value.trim();
        if (!formula) {
            feedbackMsg.style.display = "inline";
            feedbackMsg.style.color = "#FCA5A5";
            feedbackMsg.innerHTML = "Formula is empty";
            return;
        }
        
        testBtn.disabled = true;
        feedbackMsg.style.display = "inline";
        feedbackMsg.style.color = "var(--text-secondary)";
        feedbackMsg.innerHTML = `<i class="fa-solid fa-circle-notch fa-spin"></i> Testing...`;
        
        try {
            const response = await fetch(`${API_BASE}/config/test-metric`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    ...getAuthHeaders()
                },
                body: JSON.stringify({ formula })
            });
            
            const data = await response.json();
            if (!response.ok) {
                throw new Error(data.detail || `HTTP ${response.status}`);
            }
            
            feedbackMsg.style.color = "#4ADE80";
            feedbackMsg.innerHTML = `<i class="fa-solid fa-circle-check"></i> Valid!`;
        } catch (err) {
            console.error("Metric test failed:", err);
            feedbackMsg.style.color = "#FCA5A5";
            const cleanErr = err.message.replace(/[\r\n]+/g, " ");
            feedbackMsg.innerHTML = `<i class="fa-solid fa-triangle-exclamation" title="${cleanErr.replace(/"/g, '&quot;')}"></i> Invalid`;
        } finally {
            testBtn.disabled = false;
        }
    });
}

const addMetricBtn = document.getElementById("add-metric-btn");
if (addMetricBtn) {
    addMetricBtn.addEventListener("click", () => {
        createMetricCard();
    });
}

// ---------------------------------------------------------------------
// 4. POLICIES TAB RBAC/ABAC
// ---------------------------------------------------------------------
function renderPolicies(policies) {
    const container = document.getElementById("policies-container");
    container.innerHTML = "";
    
    // We render editors for each role in security policies except admin
    Object.entries(policies.roles).forEach(([role, details]) => {
        if (role === "admin") return;
        
        const card = document.createElement("div");
        card.className = "config-card role-policy-card";
        card.setAttribute("data-role", role);
        
        // Render Masking Rules list
        const maskingRules = details.masking_rules || {};
        const classifications = ["pii_name", "pii_dob", "pii_phone", "pii_email", "financial"];
        
        let maskingHtml = `<div class="form-grid" style="margin-top:8px;">`;
        classifications.forEach(cls => {
            const ruleValue = maskingRules[cls] || "none";
            maskingHtml += `
                <div class="form-group">
                    <label style="text-transform: capitalize;">${cls.replace('_', ' ')} Mask Action</label>
                    <select class="form-select policy-mask-select" data-classification="${cls}">
                        <option value="none" ${ruleValue === "none" ? "selected" : ""}>no masking (cleartext)</option>
                        <option value="mask_name" ${ruleValue === "mask_name" || (ruleValue === "mask" && cls === "pii_name") ? "selected" : ""}>mask_name (J*** D**)</option>
                        <option value="mask_dob" ${ruleValue === "mask_dob" || (ruleValue === "mask" && cls === "pii_dob") ? "selected" : ""}>mask_dob (****-**-**)</option>
                        <option value="mask_phone" ${ruleValue === "mask_phone" || (ruleValue === "mask" && cls === "pii_phone") ? "selected" : ""}>mask_phone (***-***-****)</option>
                        <option value="mask_email" ${ruleValue === "mask_email" || (ruleValue === "mask" && cls === "pii_email") ? "selected" : ""}>mask_email (m***@***.com)</option>
                        <option value="redact" ${ruleValue === "redact" ? "selected" : ""}>redact ([RESTRICTED])</option>
                    </select>
                </div>
            `;
        });
        maskingHtml += `</div>`;
        
        // Render ABAC Policies list
        const abacList = details.abac_policies || [];
        const abacData = abacList[0] || { entity_context: "", attribute_match: { user_attribute: "", db_column: "" }, fallback_action: "mask" };
        
        card.innerHTML = `
            <div class="config-card-header">
                <span style="font-weight: 700; color: #a78bfa; font-size: 0.95rem; text-transform: uppercase;">
                    <i class="fa-solid fa-user-shield"></i> Role: ${role}
                </span>
            </div>
            
            <h4 style="font-size:0.8rem; font-weight:600; color:var(--text-secondary); border-bottom:1px solid rgba(255,255,255,0.05); padding-bottom:4px; margin-top:8px;">Column Classification Masking</h4>
            ${maskingHtml}
            
            <h4 style="font-size:0.8rem; font-weight:600; color:var(--text-secondary); border-bottom:1px solid rgba(255,255,255,0.05); padding-bottom:4px; margin-top:16px;">Attribute-Based Access Control (ABAC)</h4>
            <div class="form-grid" style="margin-top:8px;">
                <div class="form-group">
                    <label>Restrict Entity Context</label>
                    <select class="form-select abac-entity-select">
                        ${getEntityOptionsHTML(abacData.entity_context)}
                    </select>
                </div>
                <div class="form-group">
                    <label>User Token Attribute</label>
                    <input type="text" class="form-input abac-user-attr" placeholder="e.g. department_id" value="${abacData.attribute_match.user_attribute}" />
                </div>
                <div class="form-group">
                    <label>DB Column Comparison</label>
                    <select class="form-select abac-db-col-select">
                        <!-- Loaded dynamically -->
                    </select>
                </div>
                <div class="form-group">
                    <label>ABAC Fail Fallback Action</label>
                    <select class="form-select abac-fallback-select">
                        <option value="mask" ${abacData.fallback_action === "mask" ? "selected" : ""}>mask</option>
                        <option value="redact" ${abacData.fallback_action === "redact" ? "selected" : ""}>redact</option>
                    </select>
                </div>
            </div>
        `;
        
        container.appendChild(card);
        
        const entSelect = card.querySelector(".abac-entity-select");
        const dbColSelect = card.querySelector(".abac-db-col-select");
        
        const syncAbacColumns = (selectedCol = "") => {
            const entName = entSelect.value;
            const entityDetails = getActiveEntityFormValues(entName);
            const tbl = entityDetails ? entityDetails.table_name : "";
            dbColSelect.innerHTML = getColumnOptionsHTML(tbl, selectedCol);
        };
        
        entSelect.addEventListener("change", () => syncAbacColumns());
        syncAbacColumns(abacData.attribute_match.db_column);
    });
}

function renderBypassGroups(securityPolicies) {
    const container = document.getElementById("groups-list-container");
    if (!container) return;
    
    container.innerHTML = "";
    
    // Ensure structure exists
    const hpGroups = securityPolicies.high_performance_groups || {};
    const bypassRoles = hpGroups.HighPerformanceQueryGroup || [];
    
    // Get all roles in the system
    const rolesList = Object.keys(securityPolicies.roles || { researcher: {}, doctor: {} });
    
    rolesList.forEach(role => {
        // Skip admin since admin is already unrestricted and bypasses cost check by default
        if (role === "admin") return;
        
        const isBypassed = bypassRoles.includes(role);
        
        const row = document.createElement("div");
        row.className = "group-bypass-row";
        row.style = "display: flex; justify-content: space-between; align-items: center; padding: 12px; background: rgba(255, 255, 255, 0.02); border: 1px solid rgba(255, 255, 255, 0.05); border-radius: 8px;";
        row.innerHTML = `
            <div style="display: flex; align-items: center; gap: 10px;">
                <i class="fa-solid fa-users" style="color: #a78bfa; font-size: 1rem;"></i>
                <div>
                    <strong style="text-transform: capitalize; color: var(--text-primary); font-size: 0.9rem;">${role}</strong>
                    <div style="font-size: 0.75rem; color: var(--text-muted); margin-top: 2px;">
                        ${role === "doctor" ? "Clinical practitioner group (ABAC filtered)" : "Research analyst group (PII masked)"}
                    </div>
                </div>
            </div>
            <div style="display: flex; align-items: center; gap: 8px;">
                <span style="font-size: 0.75rem; font-weight: 500; color: ${isBypassed ? '#34d399' : 'var(--text-muted)'};" class="bypass-status-label">${isBypassed ? 'Cost Bypass Approved' : 'Cost Safety Checked'}</span>
                <label class="switch-toggle" style="position: relative; display: inline-block; width: 40px; height: 20px; cursor: pointer;">
                    <input type="checkbox" class="group-bypass-checkbox" value="${role}" ${isBypassed ? 'checked' : ''} style="opacity: 0; width: 0; height: 0;" onchange="updateBypassCheckboxLabel(this)" />
                    <span class="slider-toggle" style="position: absolute; cursor: pointer; top: 0; left: 0; right: 0; bottom: 0; background-color: ${isBypassed ? '#34d399' : 'rgba(255,255,255,0.1)'}; transition: .3s; border-radius: 20px;">
                        <span class="slider-knob" style="position: absolute; content: ''; height: 14px; width: 14px; left: ${isBypassed ? '22px' : '3px'}; bottom: 3px; background-color: white; transition: .3s; border-radius: 50%;"></span>
                    </span>
                </label>
            </div>
        `;
        container.appendChild(row);
    });
}

// Global helper so toggling checkboxes dynamically updates UI color/labels
window.updateBypassCheckboxLabel = function(checkbox) {
    const parent = checkbox.closest(".group-bypass-row");
    const label = parent.querySelector(".bypass-status-label");
    const slider = parent.querySelector(".slider-toggle");
    const knob = parent.querySelector(".slider-knob");
    
    if (checkbox.checked) {
        label.textContent = "Cost Bypass Approved";
        label.style.color = "#34d399";
        slider.style.backgroundColor = "#34d399";
        knob.style.left = "22px";
    } else {
        label.textContent = "Cost Safety Checked";
        label.style.color = "var(--text-muted)";
        slider.style.backgroundColor = "rgba(255,255,255,0.1)";
        knob.style.left = "3px";
    }
};

// ---------------------------------------------------------------------
// 5. SERIALIZE & SUBMIT DATA
// ---------------------------------------------------------------------
if (saveSettingsBtn) {
    saveSettingsBtn.addEventListener("click", async () => {
        saveSettingsBtn.disabled = true;
        showSettingsStatus(`<i class="fa-solid fa-circle-notch fa-spin"></i> Saving...`, "var(--text-secondary)", 0);
        
        try {
            const configPayload = serializeConfigForm();
            
            const response = await fetch(`${API_BASE}/config/semantic-layer`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    ...getAuthHeaders()
                },
                body: JSON.stringify(configPayload)
            });
            
            if (!response.ok) {
                const errData = await response.json();
                throw new Error(errData.detail || `HTTP ${response.status}`);
            }
            
            showSettingsStatus(`<i class="fa-solid fa-circle-check"></i> Configurations saved & hot-reloaded!`, "#4ADE80", 5000);
            
            // Reload metadata in sidebar to reflect updates
            fetchSchemaMetadata();
        } catch (err) {
            console.error("Failed to save settings configurations:", err);
            showSettingsStatus(`<i class="fa-solid fa-triangle-exclamation"></i> Error: ${err.message}`, "#FCA5A5", 0);
        } finally {
            saveSettingsBtn.disabled = false;
        }
    });
}

// Auto-Discover Handler
const discoverSchemaBtn = document.getElementById("discover-schema-btn");
if (discoverSchemaBtn) {
    discoverSchemaBtn.addEventListener("click", async () => {
        if (!confirm("Auto-Discover will clear any unsaved Entity and Join changes in the form and reload from the active database. Proceed?")) {
            return;
        }
        
        discoverSchemaBtn.disabled = true;
        const originalText = discoverSchemaBtn.innerHTML;
        discoverSchemaBtn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Discovering...`;
        
        try {
            const response = await fetch(`${API_BASE}/config/discover`, {
                headers: getAuthHeaders()
            });
            
            if (!response.ok) {
                const errData = await response.json();
                throw new Error(errData.detail || `HTTP ${response.status}`);
            }
            
            const data = await response.json();
            if (data.success) {
                // Pre-populate configuration structures in the UI
                renderEntities(data.entities);
                renderRelationships(data.relationships);
                
                showSettingsStatus(`<i class="fa-solid fa-circle-check"></i> Schemas discovered successfully! Please review metrics & policies before saving.`, "#4ADE80", 5000);
            }
        } catch (err) {
            console.error("Auto-discovery failed:", err);
            alert("Auto-discovery failed: " + err.message);
        } finally {
            discoverSchemaBtn.disabled = false;
            discoverSchemaBtn.innerHTML = originalText;
        }
    });
}

// Export Config Handler
const exportConfigBtn = document.getElementById("export-config-btn");
if (exportConfigBtn) {
    exportConfigBtn.addEventListener("click", () => {
        try {
            const configPayload = serializeConfigForm();
            const dataStr = "data:text/json;charset=utf-8," + encodeURIComponent(JSON.stringify(configPayload, null, 2));
            const downloadAnchor = document.createElement('a');
            downloadAnchor.setAttribute("href", dataStr);
            downloadAnchor.setAttribute("download", "semantic_layer_config.json");
            document.body.appendChild(downloadAnchor);
            downloadAnchor.click();
            downloadAnchor.remove();
        } catch (err) {
            console.error("Export failed:", err);
            alert("Failed to export configuration: " + err.message);
        }
    });
}

// Import Config Handler
const importConfigBtn = document.getElementById("import-config-btn");
const importConfigFile = document.getElementById("import-config-file");
if (importConfigBtn && importConfigFile) {
    importConfigBtn.addEventListener("click", () => {
        importConfigFile.click();
    });
    
    importConfigFile.addEventListener("change", (event) => {
        const file = event.target.files[0];
        if (!file) return;
        
        const reader = new FileReader();
        reader.onload = (e) => {
            try {
                const importedConfig = JSON.parse(e.target.result);
                
                // Basic validation checks
                if (!importedConfig.entities || !importedConfig.relationships || !importedConfig.metrics || !importedConfig.security_policies) {
                    throw new Error("Invalid format: Config file must contain entities, relationships, metrics, and security_policies fields.");
                }
                
                activeConfig = importedConfig;
                
                // Render all form fields with imported data
                renderEntities(activeConfig.entities);
                renderRelationships(activeConfig.relationships);
                renderMetrics(activeConfig.metrics);
                renderPolicies(activeConfig.security_policies);
                
                showSettingsStatus(`<i class="fa-solid fa-circle-check"></i> Configuration imported successfully! Click Save & Hot-Reload to apply.`, "#4ADE80", 5000);
            } catch (err) {
                console.error("Import failed:", err);
                alert("Failed to import configuration: " + err.message);
            } finally {
                // Clear the file input selection so it triggers again on re-upload
                importConfigFile.value = "";
            }
        };
        reader.readAsText(file);
    });
}


function serializeConfigForm() {
    const payload = {
        version: activeConfig ? activeConfig.version : "1.0.0",
        entities: {},
        relationships: [],
        metrics: {},
        security_policies: {
            roles: {
                admin: { clearance: "unrestricted" }
            }
        }
    };
    
    // 1. Serialize Entities
    const entityCards = document.querySelectorAll(".entity-card");
    entityCards.forEach(card => {
        const name = card.querySelector(".entity-logical-name").value.trim();
        if (!name) return;
        
        const table_name = card.querySelector(".entity-table-select").value;
        const primary_key = card.querySelector(".entity-pk-select").value;
        const description = card.querySelector(".entity-description").value.trim();
        
        const fields = {};
        const fieldRows = card.querySelectorAll(".field-mapping-row");
        fieldRows.forEach(row => {
            const logicalKey = row.querySelector(".field-logical-key").value.trim();
            const colSelectVal = row.querySelector(".field-column-select").value;
            const classSelectVal = row.querySelector(".field-classification-select").value;
            
            if (!logicalKey || !colSelectVal) return;
            
            if (classSelectVal === "none") {
                fields[logicalKey] = colSelectVal;
            } else {
                fields[logicalKey] = {
                    column_name: colSelectVal,
                    classification: classSelectVal
                };
            }
        });
        
        payload.entities[name] = {
            table_name,
            primary_key,
            description,
            fields
        };
    });
    
    // 2. Serialize Relationships
    const relationshipCards = document.querySelectorAll(".relationship-card");
    relationshipCards.forEach(card => {
        const from_entity = card.querySelector(".rel-from-entity").value;
        const to_entity = card.querySelector(".rel-to-entity").value;
        const from_key = card.querySelector(".rel-from-key").value;
        const to_key = card.querySelector(".rel-to-key").value;
        
        if (!from_entity || !to_entity || !from_key || !to_key) return;
        
        payload.relationships.push({
            from_entity,
            to_entity,
            join_type: "many_to_one",
            join_keys: {
                from_key,
                to_key
            }
        });
    });
    
    // 3. Serialize Metrics
    const metricCards = document.querySelectorAll(".metric-card");
    metricCards.forEach(card => {
        const name = card.querySelector(".metric-name").value.trim();
        const formula = card.querySelector(".metric-formula").value.trim();
        const description = card.querySelector(".metric-description").value.trim();
        
        if (!name || !formula) return;
        
        payload.metrics[name] = {
            description,
            formula
        };
    });
    
    // 4. Serialize Policies
    const roleCards = document.querySelectorAll(".role-policy-card");
    roleCards.forEach(card => {
        const role = card.getAttribute("data-role");
        const masking_rules = {};
        
        // Serialize Masking Rules
        const maskSelects = card.querySelectorAll(".policy-mask-select");
        maskSelects.forEach(sel => {
            const classification = sel.getAttribute("data-classification");
            const ruleVal = sel.value;
            if (ruleVal !== "none") {
                masking_rules[classification] = ruleVal;
            }
        });
        
        // Serialize ABAC
        const abac_policies = [];
        const entVal = card.querySelector(".abac-entity-select").value;
        const userAttr = card.querySelector(".abac-user-attr").value.trim();
        const dbCol = card.querySelector(".abac-db-col-select").value;
        const fallback = card.querySelector(".abac-fallback-select").value;
        
        if (entVal && userAttr && dbCol) {
            abac_policies.push({
                entity_context: entVal,
                attribute_match: {
                    user_attribute: userAttr,
                    db_column: dbCol
                },
                fallback_action: fallback
            });
        }
        
        payload.security_policies.roles[role] = {
            masking_rules,
            abac_policies
        };
    });

    // 5. Serialize Bypass Groups
    payload.security_policies.high_performance_groups = {
        HighPerformanceQueryGroup: []
    };
    const groupCheckboxes = document.querySelectorAll(".group-bypass-checkbox");
    groupCheckboxes.forEach(cb => {
        if (cb.checked) {
            payload.security_policies.high_performance_groups.HighPerformanceQueryGroup.push(cb.value);
        }
    });
    
    return payload;
}


// =====================================================================
// 6. CRYPTOGRAPHIC AUDIT LOGS TAB
// =====================================================================
async function loadAuditLogs() {
    const tbody = document.getElementById("audit-logs-tbody");
    if (!tbody) return;
    
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center; padding:20px; color:var(--text-secondary);"><i class="fa-solid fa-spinner fa-spin"></i> Loading audit logs...</td></tr>`;
    
    try {
        const response = await fetch(`${API_BASE}/config/audit-logs`, {
            headers: getAuthHeaders()
        });
        
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }
        
        const data = await response.json();
        if (data.success) {
            renderAuditLogsTable(data.logs);
        } else {
            tbody.innerHTML = `<tr><td colspan="7" style="text-align:center; padding:20px; color:#FCA5A5;">Failed to load logs: ${data.error || "Unknown error"}</td></tr>`;
        }
    } catch (err) {
        console.error("Failed to load audit logs:", err);
        tbody.innerHTML = `<tr><td colspan="7" style="text-align:center; padding:20px; color:#FCA5A5;">Error: ${err.message}</td></tr>`;
    }
}

function renderAuditLogsTable(logs) {
    const tbody = document.getElementById("audit-logs-tbody");
    if (!tbody) return;
    
    if (logs.length === 0) {
        tbody.innerHTML = `<tr><td colspan="7" style="text-align:center; padding:20px; color:var(--text-muted); font-style:italic;">No audit records found.</td></tr>`;
        return;
    }
    
    tbody.innerHTML = logs.map(log => {
        const dateStr = new Date(log.timestamp).toLocaleString();
        
        // Truncate SQL and prompt for viewability
        const truncatedPrompt = log.prompt.length > 50 ? log.prompt.substring(0, 50) + "..." : log.prompt;
        const truncatedSQL = log.sql_query.length > 60 ? log.sql_query.substring(0, 60) + "..." : log.sql_query;
        
        // Tables / Columns summary
        const tablesStr = log.affected_tables.join(", ") || "none";
        
        // Dataset hash display
        const truncatedHash = log.dataset_hash.substring(0, 8) + "..." + log.dataset_hash.substring(log.dataset_hash.length - 8);
        
        return `
            <tr style="border-bottom: 1px solid rgba(255,255,255,0.05); hover:background:rgba(255,255,255,0.02);">
                <td style="padding: 10px; white-space: nowrap; color: var(--text-primary); font-size: 0.75rem;">${dateStr}</td>
                <td style="padding: 10px; white-space: nowrap;"><strong>${log.username}</strong> <span style="font-size:0.7rem; color:var(--text-muted);">(${log.role})</span></td>
                <td style="padding: 10px;" title="${log.prompt.replace(/"/g, '&quot;')}">${truncatedPrompt}</td>
                <td style="padding: 10px; font-family: monospace; font-size:0.75rem;" title="${log.sql_query.replace(/"/g, '&quot;')}">
                    <code>${truncatedSQL}</code>
                    ${log.affected_tables.length > 0 ? `<div style="font-size:0.65rem; color:#a78bfa; margin-top:2px;">Tables: ${tablesStr}</div>` : ''}
                </td>
                <td style="padding: 10px; white-space: nowrap;">${parseFloat(log.latency_ms).toFixed(1)} ms</td>
                <td style="padding: 10px; font-family: monospace; font-size: 0.7rem;" title="${log.dataset_hash}">${truncatedHash}</td>
                <td style="padding: 10px; text-align: center; color: #4ADE80; font-size:0.95rem;" class="audit-row-status" data-row-id="${log.id}">
                    <i class="fa-solid fa-circle-check" title="Chain link intact"></i>
                </td>
            </tr>
        `;
    }).join('');
}

async function verifyAuditChain() {
    const verifyBtn = document.getElementById("verify-audit-chain-btn");
    if (!verifyBtn) return;
    
    const originalHTML = verifyBtn.innerHTML;
    verifyBtn.disabled = true;
    verifyBtn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Verifying...`;
    
    showSettingsStatus(`<i class="fa-solid fa-circle-notch fa-spin"></i> Validating cryptographic chain links...`, "var(--text-secondary)", 0);
    
    try {
        const response = await fetch(`${API_BASE}/config/verify-audit-ledger`, {
            headers: getAuthHeaders()
        });
        
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }
        
        const data = await response.json();
        if (data.success && data.verified) {
            showSettingsStatus(`<i class="fa-solid fa-shield-halved"></i> Audit ledger integrity verified successfully! All chain hashes match.`, "#4ADE80", 5000);
            
            // Mark all table rows as intact
            document.querySelectorAll(".audit-row-status").forEach(td => {
                td.innerHTML = `<i class="fa-solid fa-circle-check" title="Chain link intact"></i>`;
                td.style.color = "#4ADE80";
            });
        } else {
            showSettingsStatus(`<i class="fa-solid fa-triangle-exclamation"></i> Warning: Audit ledger tampering detected!`, "#FCA5A5", 0);
            
            // Mark tampered rows in UI
            const tamperedIds = data.tampered_ids || [];
            document.querySelectorAll(".audit-row-status").forEach(td => {
                const rowId = parseInt(td.getAttribute("data-row-id"));
                if (tamperedIds.includes(rowId)) {
                    td.innerHTML = `<i class="fa-solid fa-triangle-exclamation" style="cursor:help;" title="Cryptographic signature mismatch! Row has been tampered with or modified."></i>`;
                    td.style.color = "#FCA5A5";
                }
            });
        }
    } catch (err) {
        console.error("Audit ledger validation failed:", err);
        showSettingsStatus(`<i class="fa-solid fa-triangle-exclamation"></i> Validation Error: ${err.message}`, "#FCA5A5", 0);
    } finally {
        verifyBtn.disabled = false;
        verifyBtn.innerHTML = originalHTML;
    }
}

// Wire Audit Log tab-specific event listeners
document.addEventListener("DOMContentLoaded", () => {
    const auditTabBtn = document.querySelector('button[data-tab="tab-audit-logs"]');
    if (auditTabBtn) {
        auditTabBtn.addEventListener("click", () => {
            loadAuditLogs();
        });
    }
    
    const verifyAuditChainBtn = document.getElementById("verify-audit-chain-btn");
    if (verifyAuditChainBtn) {
        verifyAuditChainBtn.addEventListener("click", () => {
            verifyAuditChain();
        });
    }

    const gitopsTabBtn = document.querySelector('button[data-tab="tab-gitops"]');
    if (gitopsTabBtn) {
        gitopsTabBtn.addEventListener("click", () => {
            loadGitInfo();
        });
    }
    
    const gitopsSyncBtn = document.getElementById("gitops-sync-btn");
    if (gitopsSyncBtn) {
        gitopsSyncBtn.addEventListener("click", async () => {
            const targetBranch = document.getElementById("gitops-target-branch").value;
            const prTitle = document.getElementById("gitops-pr-title").value.trim();
            const prDescription = document.getElementById("gitops-pr-description").value.trim();
            
            if (!targetBranch) {
                alert("Please select a target base branch to merge into.");
                return;
            }
            if (!prTitle) {
                alert("Please specify a title for the Pull Request.");
                return;
            }
            
            gitopsSyncBtn.disabled = true;
            const originalHTML = gitopsSyncBtn.innerHTML;
            gitopsSyncBtn.innerHTML = `<i class="fa-solid fa-circle-notch fa-spin"></i> Syncing...`;
            showSettingsStatus(`<i class="fa-solid fa-circle-notch fa-spin"></i> Committing, pushing, and creating Pull Request...`, "var(--text-secondary)", 0);
            
            try {
                const response = await fetch(`${API_BASE}/config/gitops/pr-sync`, {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        ...getAuthHeaders()
                    },
                    body: JSON.stringify({
                        target_branch: targetBranch,
                        pr_title: prTitle,
                        pr_description: prDescription
                    })
                });
                
                const data = await response.json();
                if (!response.ok) {
                    throw new Error(data.detail || `HTTP ${response.status}`);
                }
                
                if (data.success) {
                    showSettingsStatus(`<i class="fa-solid fa-circle-check"></i> ${data.message} <a href="${data.pr_url}" target="_blank" style="color: #60a5fa; text-decoration: underline; font-weight:600; margin-left: 4px;">View Pull Request <i class="fa-solid fa-arrow-up-right-from-square" style="font-size:0.75rem;"></i></a>`, "#4ADE80", 0);
                } else {
                    throw new Error(data.detail || "PR creation failed.");
                }
            } catch (err) {
                console.error("GitOps PR sync failed:", err);
                showSettingsStatus(`<i class="fa-solid fa-triangle-exclamation"></i> Error: ${err.message}`, "#FCA5A5", 0);
            } finally {
                gitopsSyncBtn.disabled = false;
                gitopsSyncBtn.innerHTML = originalHTML;
            }
        });
    }
});

async function loadGitInfo() {
    const activeBranchInput = document.getElementById("gitops-active-branch");
    const targetBranchSelect = document.getElementById("gitops-target-branch");
    const tokenWarning = document.getElementById("gitops-token-warning");
    const syncBtn = document.getElementById("gitops-sync-btn");
    
    if (!activeBranchInput || !targetBranchSelect) return;
    
    activeBranchInput.value = "Loading...";
    targetBranchSelect.innerHTML = `<option value="">-- Loading Branches --</option>`;
    
    try {
        const response = await fetch(`${API_BASE}/config/git-info`, {
            headers: getAuthHeaders()
        });
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }
        const data = await response.json();
        if (data.success) {
            activeBranchInput.value = data.active_branch;
            
            // Populate branch options
            let optionsHtml = `<option value="">-- Select Target Branch --</option>`;
            data.branches.forEach(b => {
                if (b !== data.active_branch) {
                    optionsHtml += `<option value="${b}">${b}</option>`;
                }
            });
            targetBranchSelect.innerHTML = optionsHtml;
            
            // Show token warning if GITHUB_TOKEN is not configured
            if (data.has_token) {
                tokenWarning.style.display = "none";
                syncBtn.disabled = false;
                syncBtn.style.opacity = "1";
            } else {
                tokenWarning.style.display = "block";
            }
        }
    } catch (err) {
        console.error("Failed to load Git metadata:", err);
        activeBranchInput.value = "Error loading branch";
        targetBranchSelect.innerHTML = `<option value="">-- Error --</option>`;
    }
}

window.__app_initialized = true;

// =====================================================================
// DYNAMIC QUERY CHARTING MODULE (v20)
// =====================================================================
let currentChartInstance = null;
let currentChartData = null;

function isChartable(data) {
    if (!Array.isArray(data) || data.length === 0) return false;
    const firstRow = data[0];
    if (typeof firstRow !== 'object' || firstRow === null) return false;
    
    // Check if there is at least one numeric value in the keys
    const keys = Object.keys(firstRow);
    let hasNumeric = false;
    keys.forEach(k => {
        const val = firstRow[k];
        if (typeof val === 'number' && !isNaN(val)) {
            hasNumeric = true;
        } else if (typeof val === 'string') {
            const num = parseFloat(val);
            if (!isNaN(num) && isFinite(num) && /^-?\d+(\.\d+)?$/.test(val.trim())) {
                hasNumeric = true;
            }
        }
    });
    return hasNumeric;
}

function openChartModal(data, encodedQuestion, headers = []) {
    const question = decodeURIComponent(encodedQuestion);
    currentChartData = data;
    
    const overlay = document.getElementById("chart-overlay");
    overlay.style.display = "flex";
    
    const firstRow = data[0];
    const keys = Object.keys(firstRow);
    
    const xSelect = document.getElementById("chart-x-select");
    const ySelect = document.getElementById("chart-y-select");
    const typeSelect = document.getElementById("chart-type-select");
    
    xSelect.innerHTML = "";
    ySelect.innerHTML = "";
    
    // Always add a fallback "Row Index" option to the X-Axis
    const rowIdxOpt = document.createElement("option");
    rowIdxOpt.value = "__row_index__";
    rowIdxOpt.textContent = "Row Index";
    xSelect.appendChild(rowIdxOpt);
    
    keys.forEach(k => {
        const colIndex = parseInt(k);
        const colLabel = (Array.isArray(firstRow) && headers && headers[colIndex]) ? headers[colIndex] : k;
        
        // Populate X-Axis options
        const xOpt = document.createElement("option");
        xOpt.value = k;
        xOpt.textContent = colLabel;
        xSelect.appendChild(xOpt);
        
        // Populate Y-Axis options with all data columns to ensure the user has option to swap/change axes
        const yOpt = document.createElement("option");
        yOpt.value = k;
        yOpt.textContent = colLabel;
        ySelect.appendChild(yOpt);
    });
    
    // Find first numeric key for default selection
    let defaultY = "";
    for (let i = 0; i < keys.length; i++) {
        const k = keys[i];
        const testVal = firstRow[k];
        let isNum = false;
        if (typeof testVal === 'number' && !isNaN(testVal)) {
            isNum = true;
        } else if (typeof testVal === 'string') {
            const num = parseFloat(testVal);
            if (!isNaN(num) && isFinite(num) && /^-?\d+(\.\d+)?$/.test(testVal.trim())) {
                isNum = true;
            }
        }
        if (isNum) {
            defaultY = k;
            break;
        }
    }
    if (!defaultY && keys.length > 0) {
        defaultY = keys[0];
    }
    if (defaultY) {
        ySelect.value = defaultY;
    }
    
    // Auto-select a non-numeric field for X-Axis if possible
    if (xSelect.options.length > 1 && ySelect.options.length > 0) {
        let selectedX = false;
        // Find first key that is NOT numeric to be X-Axis and doesn't conflict with defaultY
        for (let i = 0; i < keys.length; i++) {
            const k = keys[i];
            const testVal = firstRow[k];
            let isNum = false;
            if (typeof testVal === 'number' && !isNaN(testVal)) {
                isNum = true;
            } else if (typeof testVal === 'string') {
                const num = parseFloat(testVal);
                if (!isNaN(num) && isFinite(num) && /^-?\d+(\.\d+)?$/.test(testVal.trim())) {
                    isNum = true;
                }
            }
            if (!isNum && k !== defaultY) {
                xSelect.value = k;
                selectedX = true;
                break;
            }
        }
        // If all columns are numeric or no non-numeric column is found, default to Row Index for X-Axis
        if (!selectedX) {
            xSelect.value = "__row_index__";
        }
    }
    
    // Render chart
    renderQueryChart();
}

function closeChartModal() {
    document.getElementById("chart-overlay").style.display = "none";
    if (currentChartInstance) {
        currentChartInstance.destroy();
        currentChartInstance = null;
    }
    currentChartData = null;
}

// Attach close event to button and selects on load
document.addEventListener("DOMContentLoaded", () => {
    const closeBtn = document.getElementById("close-chart-btn");
    const overlay = document.getElementById("chart-overlay");
    
    if (closeBtn) {
        closeBtn.addEventListener("click", closeChartModal);
    }
    
    // Close modal on overlay click
    if (overlay) {
        overlay.addEventListener("click", (e) => {
            if (e.target === overlay) closeChartModal();
        });
    }
    
    const xSelect = document.getElementById("chart-x-select");
    const ySelect = document.getElementById("chart-y-select");
    const typeSelect = document.getElementById("chart-type-select");
    
    if (xSelect) xSelect.addEventListener("change", renderQueryChart);
    if (ySelect) ySelect.addEventListener("change", renderQueryChart);
    if (typeSelect) typeSelect.addEventListener("change", renderQueryChart);
});

function renderQueryChart() {
    if (!currentChartData) return;
    
    let canvas = document.getElementById("query-chart-canvas");
    if (!canvas) return;
    
    // Destroy existing instance to prevent overlapping rendering bugs
    if (currentChartInstance) {
        currentChartInstance.destroy();
        currentChartInstance = null;
    }
    
    // Recreate the canvas element to completely reset context and prevent double rendering / ghosting bugs
    const container = canvas.parentNode;
    const newCanvas = document.createElement("canvas");
    newCanvas.id = "query-chart-canvas";
    container.replaceChild(newCanvas, canvas);
    canvas = newCanvas;
    
    const xSelect = document.getElementById("chart-x-select");
    const ySelect = document.getElementById("chart-y-select");
    const xKey = xSelect.value;
    const yKey = ySelect.value;
    const type = document.getElementById("chart-type-select").value;
    
    // Dynamically rename labels for radial charts
    const xLabelEl = document.getElementById("chart-x-label");
    const yLabelEl = document.getElementById("chart-y-label");
    if (xLabelEl && yLabelEl) {
        if (type === 'pie' || type === 'doughnut') {
            xLabelEl.innerHTML = `<i class="fa-solid fa-chart-pie"></i> Slice Labels`;
            yLabelEl.innerHTML = `<i class="fa-solid fa-arrow-trend-up"></i> Slice Values`;
        } else {
            xLabelEl.innerHTML = `<i class="fa-solid fa-arrow-right-long"></i> X-Axis (Labels)`;
            yLabelEl.innerHTML = `<i class="fa-solid fa-arrow-up-long"></i> Y-Axis (Values)`;
        }
    }
    
    if (!xKey || !yKey) return;
    
    const xLabelText = xSelect.options[xSelect.selectedIndex] ? xSelect.options[xSelect.selectedIndex].text : xKey;
    const yLabelText = ySelect.options[ySelect.selectedIndex] ? ySelect.options[ySelect.selectedIndex].text : yKey;
    
    // Limit data to prevent clutter (max 25 rows)
    const displayData = currentChartData.slice(0, 25);
    
    const labels = displayData.map((row, idx) => {
        if (xKey === "__row_index__") {
            return `Row ${idx + 1}`;
        }
        return String(row[xKey] === null || row[xKey] === undefined ? 'NULL' : row[xKey]);
    });
    const values = displayData.map(row => {
        const val = row[yKey];
        if (typeof val === 'number') return val;
        const num = parseFloat(val);
        return isNaN(num) ? 0 : num;
    });
    
    const theme = document.body.getAttribute("data-theme") || "dark";
    const isDark = theme === "dark";
    
    const textColor = isDark ? "#cbd5e1" : "#334155";
    const gridColor = isDark ? "rgba(255, 255, 255, 0.08)" : "rgba(15, 23, 42, 0.08)";
    
    // Generate beautiful curated dynamic color schemes based on index
    const barBackgrounds = values.map((_, i) => {
        const hue = (260 + i * 25) % 360; // Start at purple (260) and rotate hue
        return `hsla(${hue}, 75%, 65%, 0.7)`;
    });
    const barBorders = values.map((_, i) => {
        const hue = (260 + i * 25) % 360;
        return `hsla(${hue}, 75%, 60%, 1)`;
    });
    
    const chartConfig = {
        type: type,
        data: {
            labels: labels,
            datasets: [{
                label: yLabelText,
                data: values,
                backgroundColor: type === 'line' ? 'rgba(123, 44, 191, 0.2)' : barBackgrounds,
                borderColor: type === 'line' ? '#7b2cbf' : barBorders,
                borderWidth: type === 'line' ? 3 : 1.5,
                fill: type === 'line',
                tension: type === 'line' ? 0.3 : 0
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    display: type === 'pie' || type === 'doughnut',
                    labels: {
                        color: textColor,
                        font: {
                            family: 'Outfit, sans-serif',
                            size: 11
                        }
                    }
                },
                tooltip: {
                    backgroundColor: isDark ? 'rgba(15, 23, 42, 0.95)' : 'rgba(255, 255, 255, 0.95)',
                    titleColor: isDark ? '#ffffff' : '#0f172a',
                    bodyColor: isDark ? '#cbd5e1' : '#334155',
                    borderColor: isDark ? 'rgba(255,255,255,0.08)' : 'rgba(15,23,42,0.08)',
                    borderWidth: 1,
                    titleFont: { family: 'Outfit, sans-serif', weight: '600' },
                    bodyFont: { family: 'Outfit, sans-serif' }
                }
            },
            scales: {}
        }
    };
    
    // Add scales configurations only for non-radial charts
    if (type !== 'pie' && type !== 'doughnut') {
        chartConfig.options.scales = {
            x: {
                grid: {
                    color: gridColor
                },
                ticks: {
                    color: textColor,
                    font: {
                        family: 'Outfit, sans-serif',
                        size: 10
                    }
                },
                title: {
                    display: true,
                    text: xLabelText,
                    color: textColor,
                    font: {
                        family: 'Outfit, sans-serif',
                        size: 11,
                        weight: 'bold'
                    }
                }
            },
            y: {
                grid: {
                    color: gridColor
                },
                ticks: {
                    color: textColor,
                    font: {
                        family: 'Outfit, sans-serif',
                        size: 10
                    }
                },
                title: {
                    display: true,
                    text: yLabelText,
                    color: textColor,
                    font: {
                        family: 'Outfit, sans-serif',
                        size: 11,
                        weight: 'bold'
                    }
                }
            }
        };
    }
    
    currentChartInstance = new Chart(canvas, chartConfig);
}


// =====================================================================
// EXPORT TABLE DATA TO CSV
// =====================================================================
function triggerCSVDownload(btn) {
    const container = btn.closest(".result-table-wrapper") || btn.closest(".bubble") || btn.parentElement;
    const table = container ? container.querySelector("table") : null;
    if (!table) return;
    
    const rows = Array.from(table.querySelectorAll("tr"));
    const csvContent = rows.map(row => {
        const cells = Array.from(row.querySelectorAll("th, td"));
        return cells.map(cell => {
            let text = cell.innerText.trim();
            // Remove Lock icon text or extra symbols if needed
            text = text.replace(/"/g, '""');
            return `"${text}"`;
        }).join(",");
    }).join("\n");
    
    const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.setAttribute("href", url);
    link.setAttribute("download", `query_export_${Date.now()}.csv`);
    link.style.visibility = "hidden";
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
}

// =====================================================================
// RLHF FEEDBACK HANDLING
// =====================================================================
function handleFeedback(btn, rating) {
    const widget = btn.parentElement;
    const question = decodeURIComponent(widget.getAttribute("data-question"));
    const sql = decodeURIComponent(widget.getAttribute("data-sql"));
    
    const upBtn = widget.querySelector(".upvote");
    const downBtn = widget.querySelector(".downvote");
    
    if (rating === 1) {
        upBtn.classList.add("active");
        downBtn.classList.remove("active");
        
        const existingForm = widget.parentElement.parentElement.querySelector(".feedback-form-card");
        if (existingForm) existingForm.remove();
        
        submitFeedbackData(question, sql, 1, "");
    } else {
        downBtn.classList.add("active");
        upBtn.classList.remove("active");
        
        const messageBody = widget.parentElement.parentElement;
        let formCard = messageBody.querySelector(".feedback-form-card");
        
        if (!formCard) {
            formCard = document.createElement("div");
            formCard.className = "feedback-form-card";
            formCard.innerHTML = `
                <span style="font-size: 0.72rem; font-weight:600; color:var(--text-secondary);"><i class="fa-solid fa-circle-exclamation"></i> What was incorrect about this query result?</span>
                <textarea placeholder="e.g., Column name 'gender' should be used instead of 'sex', or table joins were incorrect..."></textarea>
                <div style="display:flex; justify-content:flex-end; gap:8px;">
                    <button class="feedback-submit-btn">Submit Suggestion</button>
                </div>
            `;
            
            formCard.querySelector(".feedback-submit-btn").addEventListener("click", () => {
                const comment = formCard.querySelector("textarea").value.trim();
                submitFeedbackData(question, sql, -1, comment);
                
                formCard.innerHTML = `<span style="font-size: 0.72rem; color: var(--success); font-weight:600;"><i class="fa-solid fa-circle-check"></i> Thank you! Your feedback has been submitted to the analyst queue.</span>`;
                setTimeout(() => {
                    formCard.remove();
                }, 3000);
            });
            
            messageBody.appendChild(formCard);
        }
    }
}

async function submitFeedbackData(question, sql, rating, comment) {
    const threadId = getOrCreateThreadId();
    try {
        const response = await fetch(`${API_BASE}/feedback`, {
            method: "POST",
            headers: {
                ...getAuthHeaders(),
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                thread_id: threadId,
                question: question,
                sql_query: sql,
                rating: rating,
                comment: comment
            })
        });
        
        if (!response.ok) {
            console.error("Failed to submit feedback:", response.status);
        }
    } catch (err) {
        console.error("Network error submitting feedback:", err);
    }
}




// ===== Ontology & Genie Agent Helpers =====
function appendClarificationResponse(questionText, options = []) {
    const time = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    const messageDiv = document.createElement("div");
    messageDiv.className = "message assistant";

    const chipsHtml = (options || []).map(opt => {
        const refined = String(opt.refined_question || opt.label || "").replace(/'/g, "\\'");
        return `<button type="button" class="clarify-chip" onclick="submitQuestion('${refined}', { skip_clarification: true })">${opt.label}</button>`;
    }).join("");

    messageDiv.innerHTML = `
        <div class="avatar"><i class="fa-solid fa-robot"></i></div>
        <div class="message-content">
            <div class="bubble">
                <div class="clarification-card">
                    <div style="font-weight: 600; color: #fbbf24; margin-bottom: 4px;">
                        <i class="fa-solid fa-circle-question" style="margin-right: 6px;"></i>Clarification Needed
                    </div>
                    <div style="font-size: 0.88rem; color: var(--text-primary);">${questionText}</div>
                    <div class="clarification-chips">${chipsHtml}</div>
                </div>
            </div>
            <span class="msg-time">${time}</span>
        </div>
    `;
    chatMessages.appendChild(messageDiv);
}

async function loadOntologySidebar() {
    const container = document.getElementById("ontology-browser-container");
    if (!container) return;
    container.innerHTML = `<div class="loading-schema"><i class="fa-solid fa-circle-notch fa-spin"></i> <span>Loading ontology...</span></div>`;
    try {
        const res = await fetch(`${API_BASE}/config/ontology`, { headers: getAuthHeaders() });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const stats = data.stats || {};
        const valStats = data.value_index_stats || {};
        const concepts = data.concepts || [];
        const axioms = data.axioms || {};

        let html = `
            <div class="ontology-card" style="border-color: rgba(139,92,246,0.3);">
                <div style="font-weight: 600; color: #c4b5fd; margin-bottom: 4px;">Ontology & Value Index</div>
                <div style="font-size: 0.74rem; color: var(--text-secondary);">
                    Concepts: <strong>${stats.concept_count || 0}</strong> | Axioms: <strong>${stats.axiom_count || 0}</strong><br/>
                    Indexed Values: <strong>${valStats.distinct_values || 0}</strong> across ${(valStats.indexed_tables || []).length} tables
                </div>
            </div>
            <div style="font-size: 0.72rem; text-transform: uppercase; color: var(--text-muted); margin: 8px 0 4px;">Concepts (is_a)</div>
        `;
        concepts.forEach(c => {
            const chain = (c.hierarchy || []).join(" → ");
            html += `
                <div class="ontology-card">
                    <div style="font-weight: 600; color: #93c5fd;">${c.name}</div>
                    <div style="font-size: 0.72rem; color: var(--text-muted);">${chain} (${c.table || 'N/A'})</div>
                    ${c.filter ? `<code style="font-size: 0.68rem; color: #6ee7b7;">${c.filter}</code>` : ''}
                </div>
            `;
        });
        html += `<div style="font-size: 0.72rem; text-transform: uppercase; color: var(--text-muted); margin: 8px 0 4px;">Clinical Axioms</div>`;
        Object.entries(axioms).forEach(([axName, ax]) => {
            html += `
                <div class="ontology-card">
                    <div style="font-weight: 600; color: #fcd34d;">${axName}</div>
                    <div style="font-size: 0.72rem; color: var(--text-secondary);">${ax.description || ''}</div>
                    <code style="font-size: 0.68rem; color: #fca5a5;">${ax.sql_rule || ''}</code>
                </div>
            `;
        });
        container.innerHTML = html;
    } catch (err) {
        container.innerHTML = `<div style="color:#fca5a5; padding:8px;">Failed to load ontology: ${err.message}</div>`;
    }
}

async function runGenieBenchmarksUI() {
    const summaryEl = document.getElementById("benchmarks-summary");
    const listEl = document.getElementById("benchmarks-results-list");
    const liveToggle = document.getElementById("benchmarks-live-llm-toggle");
    if (!summaryEl || !listEl) return;

    const runLive = liveToggle ? liveToggle.checked : false;
    summaryEl.innerHTML = `<i class="fa-solid fa-circle-notch fa-spin"></i> Running Genie benchmark suite (${runLive ? 'Live LLM' : 'Golden SQL'})...`;
    listEl.innerHTML = "";
    try {
        const headers = getAuthHeaders();
        headers["Content-Type"] = "application/json";
        const res = await fetch(`${API_BASE}/config/benchmarks/run`, {
            method: "POST",
            headers: headers,
            body: JSON.stringify({ run_live_llm: runLive })
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const historyCount = (data.history || []).length;
        summaryEl.innerHTML = `
            <span style="font-weight: 600; color: ${data.accuracy_pct >= 80 ? '#4ade80' : '#fbbf24'};">
                Benchmark Score (${data.run_mode || 'golden_sql'}): ${data.passed}/${data.total} Passed (${data.accuracy_pct}%)
            </span>
            <span style="color: var(--text-muted); font-size: 0.75rem; margin-left: 10px;">History Runs: ${historyCount}</span>
        `;
        listEl.innerHTML = (data.results || []).map(r => `
            <div style="background: rgba(255,255,255,0.03); border: 1px solid ${r.passed ? 'rgba(16,185,129,0.3)' : 'rgba(239,68,68,0.3)'}; border-radius: 6px; padding: 8px 10px; font-size: 0.78rem;">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <span style="font-weight: 600; color: ${r.passed ? '#4ade80' : '#f87171'};">
                        ${r.passed ? 'PASS' : 'FAIL'} — ${r.category}: ${r.question}
                    </span>
                    <span style="color: var(--text-muted); font-size: 0.72rem;">${r.latency_ms} ms</span>
                </div>
                <div style="color: var(--text-secondary); font-size: 0.72rem; margin-top: 4px;">
                    Tables: [${(r.retrieved_tables || []).join(", ")}] | Rows: ${r.row_count}
                </div>
            </div>
        `).join("");
    } catch (err) {
        summaryEl.innerHTML = `<span style="color:#f87171;">Benchmark run failed: ${err.message}</span>`;
    }
}

async function loadOntologyEditorUI() {
    const editor = document.getElementById("ontology-json-editor");
    const statusEl = document.getElementById("ontology-editor-status");
    if (!editor) return;
    try {
        const res = await fetch(`${API_BASE}/config/ontology`, { headers: getAuthHeaders() });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const conceptsDict = {};
        (data.concepts || []).forEach(c => {
            conceptsDict[c.name] = {
                is_a: c.is_a,
                description: c.description,
                keywords: c.keywords || [],
                filter: c.filter
            };
        });
        const editable = {
            concepts: conceptsDict,
            synonyms: data.synonyms || {},
            value_mappings: data.value_mappings || {},
            axioms: data.axioms || {}
        };
        editor.value = JSON.stringify(editable, null, 2);
        renderOntologyVisualGraph(data.concepts || []);
        if (statusEl) statusEl.innerHTML = "";
    } catch (err) {
        if (statusEl) statusEl.innerHTML = `<span style="color:#f87171;">Failed to load ontology: ${err.message}</span>`;
    }
}

async function saveOntologyEditorUI() {
    const editor = document.getElementById("ontology-json-editor");
    const statusEl = document.getElementById("ontology-editor-status");
    if (!editor || !statusEl) return;
    try {
        const parsed = JSON.parse(editor.value);
        const headers = getAuthHeaders();
        headers["Content-Type"] = "application/json";
        const res = await fetch(`${API_BASE}/config/ontology`, {
            method: "POST",
            headers: headers,
            body: JSON.stringify(parsed)
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        statusEl.innerHTML = `<span style="color:#4ade80;"><i class="fa-solid fa-check"></i> ${data.message}</span>`;
    } catch (err) {
        statusEl.innerHTML = `<span style="color:#f87171;">Save failed: ${err.message}</span>`;
    }
}


async function scanIntelligenceUI() {
    const bannerEl = document.getElementById("vector-library-stats-banner");
    const listEl = document.getElementById("intelligence-candidates-list");
    if (!bannerEl || !listEl) return;

    bannerEl.innerHTML = `<i class="fa-solid fa-circle-notch fa-spin"></i> Scanning audit logs, feedback, and persistent vector index...`;
    listEl.innerHTML = "";
    try {
        const res = await fetch(`${API_BASE}/config/discover-intelligence`, { headers: getAuthHeaders() });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const stats = data.vector_library_stats || {};

        bannerEl.innerHTML = `
            <div style="display:flex; justify-content:space-between; flex-wrap:wrap; gap:8px;">
                <span><strong>Vector Few-Shot Library:</strong> ${stats.total_examples || 0} examples | ${stats.vector_store_count || 0} persisted vectors (<code style="color:#c4b5fd;">${stats.backend_mode || 'tfidf_persistent'}</code>)</span>
                <span style="color:var(--text-muted);">Scanned: ${data.scanned_audit_count || 0} audit logs, ${data.scanned_feedback_count || 0} feedback rows</span>
            </div>
        `;

        const metrics = data.candidate_metrics || [];
        const fewShots = data.candidate_few_shots || [];
        const synonyms = data.candidate_synonyms || [];

        let html = "";
        if (metrics.length === 0 && fewShots.length === 0 && synonyms.length === 0) {
            html = `<div style="font-size:0.8rem; color:var(--text-muted); padding:8px;">No new unpromoted candidates discovered yet. Run more queries or submit positive feedback to generate recommendations.</div>`;
        }

        metrics.forEach((m, idx) => {
            const payloadStr = encodeURIComponent(JSON.stringify(m));
            html += `
                <div class="ontology-card" style="display:flex; justify-content:space-between; align-items:center; gap:10px;">
                    <div>
                        <div style="font-weight:600; color:#4ade80;">Candidate Metric: ${m.name} (freq: ${m.frequency})</div>
                        <code style="font-size:0.72rem; color:#93c5fd;">${m.formula}</code>
                    </div>
                    <button class="action-btn" onclick="approveCandidateUI('metric', '${payloadStr}', this)" style="white-space:nowrap;">Approve & Promote</button>
                </div>
            `;
        });

        fewShots.forEach((fs) => {
            const payloadStr = encodeURIComponent(JSON.stringify(fs));
            html += `
                <div class="ontology-card" style="display:flex; justify-content:space-between; align-items:center; gap:10px;">
                    <div>
                        <div style="font-weight:600; color:#60a5fa;">Candidate Few-Shot: "${fs.question}"</div>
                        <code style="font-size:0.72rem; color:#cbd5e1;">${fs.sql}</code>
                    </div>
                    <button class="action-btn" onclick="approveCandidateUI('few_shot', '${payloadStr}', this)" style="white-space:nowrap;">Approve & Promote</button>
                </div>
            `;
        });

        synonyms.forEach((s) => {
            const payloadStr = encodeURIComponent(JSON.stringify(s));
            html += `
                <div class="ontology-card" style="display:flex; justify-content:space-between; align-items:center; gap:10px;">
                    <div>
                        <div style="font-weight:600; color:#fbbf24;">Candidate Synonym: "${s.synonym}" → ${s.target}</div>
                        <div style="font-size:0.72rem; color:var(--text-secondary);">${s.reason}</div>
                    </div>
                    <button class="action-btn" onclick="approveCandidateUI('synonym', '${payloadStr}', this)" style="white-space:nowrap;">Approve & Promote</button>
                </div>
            `;
        });

        listEl.innerHTML = html;
    } catch (err) {
        bannerEl.innerHTML = `<span style="color:#f87171;">Intelligence scan failed: ${err.message}</span>`;
    }
}

async function approveCandidateUI(candidateType, encodedPayload, btnEl) {
    try {
        const payload = JSON.parse(decodeURIComponent(encodedPayload));
        const headers = getAuthHeaders();
        headers["Content-Type"] = "application/json";
        const res = await fetch(`${API_BASE}/config/approve-candidate`, {
            method: "POST",
            headers: headers,
            body: JSON.stringify({ candidate_type: candidateType, payload })
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        if (btnEl) {
            btnEl.textContent = "Promoted!";
            btnEl.disabled = true;
            btnEl.style.color = "#4ade80";
        }
    } catch (err) {
        alert("Failed to promote candidate: " + err.message);
    }
}


function renderOntologyVisualGraph(concepts) {
    const container = document.getElementById("ontology-visual-graph");
    if (!container) return;
    if (!concepts || concepts.length === 0) {
        container.innerHTML = `<div style="color:var(--text-muted); font-size:0.78rem; padding:12px;">No ontology concepts defined.</div>`;
        return;
    }

    const roots = [...new Set(concepts.map(c => c.is_a || c.name))];
    const width = Math.max(660, concepts.length * 140);
    const height = 165;
    let svg = `<svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" xmlns="http://www.w3.org/2000/svg" style="font-family: Inter, sans-serif;">`;
    svg += `<defs><marker id="onto-arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L7,3 z" fill="#8b5cf6" /></marker></defs>`;

    const rootPositions = {};
    const rootSpacing = width / Math.max(1, roots.length);
    roots.forEach((r, idx) => {
        const cx = rootSpacing * idx + rootSpacing / 2;
        const cy = 28;
        rootPositions[r] = { x: cx, y: cy };
        svg += `<rect x="${cx - 58}" y="${cy - 16}" width="116" height="32" rx="8" fill="rgba(59,130,246,0.22)" stroke="#60a5fa" stroke-width="1.5" />`;
        svg += `<text x="${cx}" y="${cy + 4}" text-anchor="middle" fill="#e2e8f0" font-size="11" font-weight="600">${r}</text>`;
    });

    const childSpacing = width / Math.max(1, concepts.length);
    concepts.forEach((c, idx) => {
        const cx = childSpacing * idx + childSpacing / 2;
        const cy = 122;
        const parentPos = rootPositions[c.is_a || c.name];
        if (parentPos) {
            svg += `<line x1="${cx}" y1="${cy - 18}" x2="${parentPos.x}" y2="${parentPos.y + 18}" stroke="#8b5cf6" stroke-width="1.5" stroke-dasharray="4 2" marker-end="url(#onto-arrow)" />`;
            svg += `<text x="${(cx + parentPos.x) / 2}" y="${(cy + parentPos.y) / 2}" text-anchor="middle" fill="#a78bfa" font-size="9">is_a</text>`;
        }
        svg += `<rect x="${cx - 64}" y="${cy - 18}" width="128" height="36" rx="8" fill="rgba(139,92,246,0.2)" stroke="#a78bfa" stroke-width="1.5" />`;
        svg += `<text x="${cx}" y="${cy - 1}" text-anchor="middle" fill="#f8fafc" font-size="10.5" font-weight="600">${c.name}</text>`;
        svg += `<text x="${cx}" y="${cy + 12}" text-anchor="middle" fill="#94a3b8" font-size="9">table: ${c.table || 'N/A'}</text>`;
    });

    svg += `</svg>`;
    container.innerHTML = svg;
}

async function runAuditDaemonScanUI() {
    const banner = document.getElementById("audit-daemon-status-banner");
    if (!banner) return;
    banner.innerHTML = `<i class="fa-solid fa-circle-notch fa-spin"></i> Running Audit Verification Daemon scan...`;
    try {
        const res = await fetch(`${API_BASE}/config/audit-daemon/scan`, {
            method: "POST",
            headers: getAuthHeaders()
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const ok = data.verified && !data.tamper_detected;
        banner.innerHTML = `
            <span style="font-weight:600; color:${ok ? '#4ade80' : '#f87171'};">
                <i class="fa-solid ${ok ? 'fa-shield-check' : 'fa-triangle-exclamation'}"></i>
                Daemon Scan: ${ok ? 'VERIFIED' : 'TAMPER DETECTED'}
            </span>
            <span style="margin-left:10px; color:var(--text-muted);">Records: ${data.total_records || 0} | Checked at ${data.timestamp || ''}</span>
        `;
    } catch (err) {
        banner.innerHTML = `<span style="color:#f87171;">Daemon scan failed: ${err.message}</span>`;
    }
}

async function loadKPIMonitorsUI() {
    const listEl = document.getElementById("kpi-monitors-list");
    if (!listEl) return;
    listEl.innerHTML = `<div style="color:var(--text-muted); font-size:0.8rem;">Loading KPI monitors...</div>`;
    try {
        const res = await fetch(`${API_BASE}/config/kpi-monitors`, { headers: getAuthHeaders() });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const monitors = data.monitors || [];
        if (monitors.length === 0) {
            listEl.innerHTML = `<div style="color:var(--text-muted); font-size:0.8rem;">No KPI monitors configured yet.</div>`;
            return;
        }
        listEl.innerHTML = monitors.map(m => `
            <div class="ontology-card" style="display:flex; justify-content:space-between; align-items:center; gap:10px;">
                <div>
                    <div style="font-weight:600; color:${m.alert_triggered ? '#fbbf24' : '#93c5fd'};">
                        ${m.name} (${m.threshold_op} ${m.threshold_value})
                        ${m.last_value !== null && m.last_value !== undefined ? `— Last: <strong>${m.last_value}</strong>` : ''}
                        ${m.alert_triggered ? `<span style="margin-left:6px; color:#f87171;">[ALERT]</span>` : ''}
                    </div>
                    <code style="font-size:0.72rem; color:var(--text-secondary);">${m.sql_query}</code>
                </div>
                <button class="action-btn" onclick="deleteKPIMonitorUI(${m.id})" style="color:#f87171; border-color:rgba(239,68,68,0.3);">Delete</button>
            </div>
        `).join("");
    } catch (err) {
        listEl.innerHTML = `<div style="color:#f87171; font-size:0.8rem;">Failed to load KPI monitors: ${err.message}</div>`;
    }
}

async function createKPIMonitorUI() {
    const name = (document.getElementById("kpi-name-input")?.value || "").trim();
    const sqlQuery = (document.getElementById("kpi-sql-input")?.value || "").trim();
    const thresholdOp = document.getElementById("kpi-op-select")?.value || ">";
    const thresholdVal = parseFloat(document.getElementById("kpi-threshold-input")?.value || "0");
    if (!name || !sqlQuery) return;
    try {
        const headers = getAuthHeaders();
        headers["Content-Type"] = "application/json";
        const res = await fetch(`${API_BASE}/config/kpi-monitors`, {
            method: "POST",
            headers: headers,
            body: JSON.stringify({
                name,
                question: name,
                sql_query: sqlQuery,
                threshold_op: thresholdOp,
                threshold_value: thresholdVal
            })
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        document.getElementById("kpi-name-input").value = "";
        document.getElementById("kpi-sql-input").value = "";
        loadKPIMonitorsUI();
    } catch (err) {
        alert("Failed to create KPI monitor: " + err.message);
    }
}

async function runKPIMonitorsUI() {
    try {
        const res = await fetch(`${API_BASE}/config/kpi-monitors/run`, {
            method: "POST",
            headers: getAuthHeaders()
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        loadKPIMonitorsUI();
    } catch (err) {
        alert("Failed to evaluate KPI monitors: " + err.message);
    }
}

async function deleteKPIMonitorUI(monitorId) {
    try {
        const res = await fetch(`${API_BASE}/config/kpi-monitors/${monitorId}`, {
            method: "DELETE",
            headers: getAuthHeaders()
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        loadKPIMonitorsUI();
    } catch (err) {
        alert("Failed to delete KPI monitor: " + err.message);
    }
}


async function pinQueryAsKPI(btnEl) {
    if (!btnEl) return;
    const question = decodeURIComponent(btnEl.getAttribute("data-question") || "Pinned KPI");
    const sqlQuery = decodeURIComponent(btnEl.getAttribute("data-sql") || "");
    if (!sqlQuery) return;
    try {
        const headers = getAuthHeaders();
        headers["Content-Type"] = "application/json";
        const res = await fetch(`${API_BASE}/config/kpi-monitors`, {
            method: "POST",
            headers: headers,
            body: JSON.stringify({
                name: question.substring(0, 60),
                question: question,
                sql_query: sqlQuery,
                threshold_op: ">",
                threshold_value: 0
            })
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        btnEl.innerHTML = `<i class="fa-solid fa-check" style="color:#4ade80;"></i> Pinned!`;
        btnEl.disabled = true;
    } catch (err) {
        alert("Failed to pin KPI monitor: " + err.message);
    }
}

function exportExecutiveBrief(btnEl) {
    if (!btnEl) return;
    const question = decodeURIComponent(btnEl.getAttribute("data-question") || "Analysis");
    const sqlQuery = decodeURIComponent(btnEl.getAttribute("data-sql") || "");
    const summary = decodeURIComponent(btnEl.getAttribute("data-summary") || "");
    const assumptions = JSON.parse(decodeURIComponent(btnEl.getAttribute("data-assumptions") || "[]"));
    const steps = JSON.parse(decodeURIComponent(btnEl.getAttribute("data-steps") || "[]"));

    let md = `# Executive Data Brief\n\n**Question:** ${question}\n\n`;
    md += `## Summary\n\n${summary}\n\n`;
    if (assumptions.length > 0) {
        md += `## Assumptions & Ontology Grounding\n\n${assumptions.map(a => `- ${a}`).join("\n")}\n\n`;
    }
    if (steps.length > 0) {
        md += `## Deep Analysis Steps\n\n`;
        steps.forEach(s => {
            md += `### Step ${s.step}: ${s.title}\n${s.summary || ""}\n\`\`\`sql\n${s.sql || ""}\n\`\`\`\n\n`;
        });
    }
    if (sqlQuery) {
        md += `## Primary SQL\n\n\`\`\`sql\n${sqlQuery}\n\`\`\`\n`;
    }

    const blob = new Blob([md], { type: "text/markdown;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "executive_brief.md";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
}


async function loadCatalogLineageUI() {
    const panel = document.getElementById("catalog-lineage-panel");
    if (!panel) return;
    panel.style.display = "block";
    panel.innerHTML = `<i class="fa-solid fa-circle-notch fa-spin"></i> Loading Unity Catalog lineage & sensitivity tags...`;
    try {
        const res = await fetch(`${API_BASE}/config/lineage-graph`, { headers: getAuthHeaders() });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const stats = data.stats || {};
        const tableNodes = (data.nodes || []).filter(n => n.type === "table");
        panel.innerHTML = `
            <div style="font-weight:600; color:#93c5fd; margin-bottom:6px;">
                Catalog Lineage Graph: ${stats.tables || 0} Tables → ${stats.metrics || 0} Metrics → ${stats.kpi_monitors || 0} KPI Monitors (${stats.edges || 0} edges)
            </div>
            <div style="display:flex; flex-wrap:wrap; gap:6px;">
                ${tableNodes.map(n => `
                    <span style="padding:3px 8px; border-radius:6px; background:rgba(255,255,255,0.05); border:1px solid rgba(255,255,255,0.1); font-size:0.72rem;">
                        <strong>${n.label}</strong>
                        ${(n.tags || []).length ? ` <span style="color:#fbbf24;">[${n.tags.join(", ")}]</span>` : ""}
                    </span>
                `).join("")}
            </div>
        `;
    } catch (err) {
        panel.innerHTML = `<span style="color:#f87171;">Failed to load lineage graph: ${err.message}</span>`;
    }
}


// ===== Genie Spaces & Lakeview Dashboards UI =====
let __cachedDashboards = [];

async function loadGenieSpaces() {
    const sel = document.getElementById("genie-space-select");
    if (!sel || !localStorage.getItem("access_token")) return;
    try {
        const res = await fetch(`${API_BASE}/spaces`, { headers: getAuthHeaders() });
        if (!res.ok) return;
        const data = await res.json();
        const current = sel.value || "default";
        sel.innerHTML = (data.spaces || []).map(sp =>
            `<option value="${sp.id}">Space: ${sp.name}</option>`
        ).join("");
        if ([...sel.options].some(o => o.value === current)) sel.value = current;
    } catch (e) {
        console.warn("Could not load Genie spaces:", e);
    }
}

async function loadDashboardsUI() {
    const sel = document.getElementById("dashboard-select");
    const grid = document.getElementById("dashboard-widgets-grid");
    if (!sel || !grid) return;
    grid.innerHTML = `<div style="color:var(--text-muted); font-size:0.8rem;">Loading dashboards...</div>`;
    try {
        const res = await fetch(`${API_BASE}/dashboards`, { headers: getAuthHeaders() });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        __cachedDashboards = data.dashboards || [];
        const prevId = sel.value;
        sel.innerHTML = __cachedDashboards.map(d => `<option value="${d.id}">${d.name} (${(d.widgets || []).length} widgets)</option>`).join("");
        if (prevId && [...sel.options].some(o => o.value === prevId)) sel.value = prevId;
        renderSelectedDashboard();
    } catch (err) {
        grid.innerHTML = `<div style="color:#f87171;">Failed to load dashboards: ${err.message}</div>`;
    }
}

function renderSelectedDashboard() {
    const sel = document.getElementById("dashboard-select");
    const grid = document.getElementById("dashboard-widgets-grid");
    const filterTerm = (document.getElementById("dashboard-widget-filter")?.value || "").trim().toLowerCase();
    if (!sel || !grid) return;
    const dashId = parseInt(sel.value, 10);
    const dash = __cachedDashboards.find(d => d.id === dashId) || __cachedDashboards[0];
    const visSel = document.getElementById("dashboard-visibility-select");
    if (visSel && dash) visSel.value = dash.visibility || "private";
    if (dash) connectDashboardWS(dash.id);
    let widgets = (dash && dash.widgets) ? dash.widgets : [];
    if (filterTerm) {
        widgets = widgets.filter(w =>
            (w.title || "").toLowerCase().includes(filterTerm) ||
            (w.sql_query || "").toLowerCase().includes(filterTerm)
        );
    }
    if (!dash || widgets.length === 0) {
        grid.innerHTML = `<div style="color:var(--text-muted); font-size:0.82rem; padding:12px;">No matching widgets on this dashboard. Use "Pin to Dashboard" on any query result in chat.</div>`;
        return;
    }

    const chartsToRender = [];
    grid.innerHTML = widgets.map(w => {
        const rows = Array.isArray(w.last_result) ? w.last_result : [];
        let bodyHtml = `<div style="font-size:0.75rem; color:var(--text-muted);">No rows (click Refresh All)</div>`;

        if (rows.length === 1 && ((Array.isArray(rows[0]) && rows[0].length === 1) || (typeof rows[0] === "object" && rows[0] !== null && Object.keys(rows[0]).length === 1))) {
            const val = Array.isArray(rows[0]) ? rows[0][0] : Object.values(rows[0])[0];
            bodyHtml = `<div class="dashboard-kpi-stat" style="font-size:2rem; font-weight:700; color:#4ade80; padding:12px 0; text-align:center;">${val}</div>`;
        } else if (rows.length > 1 && typeof Chart !== "undefined") {
            const firstRow = rows[0];
            const vals = Array.isArray(firstRow) ? firstRow : Object.values(firstRow || {});
            if (vals.length >= 2 && !isNaN(parseFloat(vals[vals.length - 1]))) {
                const canvasId = `dash-chart-${w.id}`;
                chartsToRender.push({ canvasId, rows, wType: (w.widget_type === "line" ? "line" : "bar") });
                bodyHtml = `<div style="height:170px; position:relative;"><canvas id="${canvasId}"></canvas></div>`;
            } else {
                const preview = rows.slice(0, 5).map(r => `<tr>${(Array.isArray(r) ? r : Object.values(r)).map(c => `<td style="padding:4px 6px; border-bottom:1px solid rgba(255,255,255,0.05);">${c}</td>`).join("")}</tr>`).join("");
                bodyHtml = `<table style="width:100%; font-size:0.75rem; border-collapse:collapse;">${preview}</table>`;
            }
        } else if (rows.length > 0) {
            const preview = rows.slice(0, 5).map(r => `<tr>${(Array.isArray(r) ? r : Object.values(r)).map(c => `<td style="padding:4px 6px; border-bottom:1px solid rgba(255,255,255,0.05);">${c}</td>`).join("")}</tr>`).join("");
            bodyHtml = `<table style="width:100%; font-size:0.75rem; border-collapse:collapse;">${preview}</table>`;
        }

        return `
            <div class="ontology-card" style="padding:12px; display:flex; flex-direction:column; gap:8px;">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <strong style="color:#93c5fd; font-size:0.85rem;">${w.title}</strong>
                    <button class="action-btn" onclick="deleteDashboardWidgetUI(${dash.id}, ${w.id})" style="font-size:0.7rem; padding:2px 6px; color:#f87171;">Remove</button>
                </div>
                <code style="font-size:0.68rem; color:var(--text-muted);">${w.sql_query}</code>
                ${bodyHtml}
            </div>
        `;
    }).join("");

    chartsToRender.forEach(cfg => {
        const ctx = document.getElementById(cfg.canvasId)?.getContext("2d");
        if (!ctx) return;
        const labels = cfg.rows.slice(0, 12).map(r => String(Array.isArray(r) ? r[0] : Object.values(r)[0]));
        const dataVals = cfg.rows.slice(0, 12).map(r => {
            const arr = Array.isArray(r) ? r : Object.values(r);
            return parseFloat(arr[arr.length - 1]) || 0;
        });
        new Chart(ctx, {
            type: cfg.wType,
            data: {
                labels,
                datasets: [{
                    label: "Value",
                    data: dataVals,
                    backgroundColor: "rgba(96, 165, 250, 0.55)",
                    borderColor: "#60a5fa",
                    borderWidth: 1.5
                }]
            },
            options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } }
        });
    });
}

async function createDashboardUI() {
    const inp = document.getElementById("new-dashboard-name");
    const name = (inp?.value || "").trim();
    if (!name) return;
    const headers = getAuthHeaders();
    headers["Content-Type"] = "application/json";
    await fetch(`${API_BASE}/dashboards`, {
        method: "POST",
        headers: headers,
        body: JSON.stringify({ name })
    });
    if (inp) inp.value = "";
    loadDashboardsUI();
}

async function refreshDashboardUI() {
    const sel = document.getElementById("dashboard-select");
    if (!sel || !sel.value) return;
    await fetch(`${API_BASE}/dashboards/${sel.value}/refresh`, {
        method: "POST",
        headers: getAuthHeaders()
    });
    loadDashboardsUI();
}

async function deleteDashboardWidgetUI(dashboardId, widgetId) {
    await fetch(`${API_BASE}/dashboards/${dashboardId}/widgets/${widgetId}`, {
        method: "DELETE",
        headers: getAuthHeaders()
    });
    loadDashboardsUI();
}

async function pinToDashboardUI(btnEl) {
    if (!btnEl) return;
    const title = decodeURIComponent(btnEl.getAttribute("data-question") || "Pinned Widget").substring(0, 60);
    const sqlQuery = decodeURIComponent(btnEl.getAttribute("data-sql") || "");
    const lastResult = JSON.parse(decodeURIComponent(btnEl.getAttribute("data-result") || "[]"));
    if (!sqlQuery) return;
    try {
        const listRes = await fetch(`${API_BASE}/dashboards`, { headers: getAuthHeaders() });
        const listData = await listRes.json();
        const dashId = (listData.dashboards && listData.dashboards[0]) ? listData.dashboards[0].id : 1;

        const headers = getAuthHeaders();
        headers["Content-Type"] = "application/json";
        const res = await fetch(`${API_BASE}/dashboards/${dashId}/widgets`, {
            method: "POST",
            headers: headers,
            body: JSON.stringify({ title, sql_query: sqlQuery, question: title, widget_type: "table", last_result: lastResult })
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        btnEl.innerHTML = `<i class="fa-solid fa-check" style="color:#4ade80;"></i> Dashboard Pinned!`;
        btnEl.disabled = true;
    } catch (err) {
        alert("Failed to pin to dashboard: " + err.message);
    }
}


async function checkLakehouseDriftUI() {
    const panel = document.getElementById("lakehouse-drift-panel");
    if (!panel) return;
    panel.style.display = "block";
    panel.innerHTML = `<i class="fa-solid fa-circle-notch fa-spin"></i> Running Lakehouse Schema Drift & Data Quality checks...`;
    try {
        const [driftRes, qualRes] = await Promise.all([
            fetch(`${API_BASE}/config/schema-drift`, { headers: getAuthHeaders() }),
            fetch(`${API_BASE}/config/data-quality`, { headers: getAuthHeaders() })
        ]);
        if (!driftRes.ok || !qualRes.ok) throw new Error("Failed to fetch monitoring results");
        const drift = await driftRes.json();
        const qual = await qualRes.json();
        panel.innerHTML = `
            <div style="font-weight:600; color:${drift.drift_detected ? '#f87171' : '#4ade80'}; margin-bottom:4px;">
                Schema Drift: ${drift.drift_detected ? 'DRIFT DETECTED' : 'NO DRIFT'} (Checked ${drift.checked_entities} entities, ${drift.unmapped_tables.length} unmapped DB tables)
            </div>
            <div style="color:var(--text-secondary);">
                Data Quality: Profiled <strong>${qual.tables_profiled}</strong> tables | Alerts: <strong style="color:${qual.alert_count > 0 ? '#fbbf24' : '#4ade80'};">${qual.alert_count}</strong>
            </div>
        `;
    } catch (err) {
        panel.innerHTML = `<span style="color:#f87171;">Monitoring check failed: ${err.message}</span>`;
    }
}


async function loadAIOpsUI() {
    const telPanel = document.getElementById("ai-gateway-telemetry-panel");
    const connPanel = document.getElementById("connectors-list-panel");
    if (!telPanel || !connPanel) return;

    telPanel.innerHTML = `<i class="fa-solid fa-circle-notch fa-spin"></i> Loading AI Gateway telemetry...`;
    connPanel.innerHTML = "";
    try {
        const [gwRes, connRes] = await Promise.all([
            fetch(`${API_BASE}/config/ai-gateway`, { headers: getAuthHeaders() }),
            fetch(`${API_BASE}/config/connectors`, { headers: getAuthHeaders() })
        ]);
        if (!gwRes.ok || !connRes.ok) throw new Error("Failed to load AI Ops data");
        const gw = await gwRes.json();
        const connData = await connRes.json();

        const providersHtml = (gw.providers || []).map(p => `
            <span style="padding:3px 8px; border-radius:6px; font-size:0.72rem; background:${p.configured ? 'rgba(16,185,129,0.15)' : 'rgba(255,255,255,0.05)'}; border:1px solid ${p.configured ? 'rgba(16,185,129,0.35)' : 'rgba(255,255,255,0.1)'}; color:${p.configured ? '#4ade80' : '#94a3b8'};">
                ${p.provider} (${p.configured ? 'ready' : 'unconfigured'})
            </span>
        `).join(" ");

        const tenants = Object.entries(gw.usage_by_tenant || {});
        const tenantHtml = tenants.length > 0
            ? tenants.map(([tid, u]) => `<div style="font-size:0.74rem; color:var(--text-secondary);">Tenant <strong>${tid}</strong>: ${u.requests} reqs | ${u.total_tokens} tokens | \$${u.estimated_cost_usd}</div>`).join("")
            : `<div style="font-size:0.74rem; color:var(--text-muted);">No tenant queries recorded in this session yet.</div>`;

        telPanel.innerHTML = `
            <div style="font-weight:600; color:#c4b5fd; margin-bottom:6px;">Provider Chain (Failovers: ${gw.failover_count || 0})</div>
            <div style="display:flex; flex-wrap:wrap; gap:6px; margin-bottom:8px;">${providersHtml}</div>
            <div style="font-weight:600; color:#93c5fd; margin-bottom:4px;">Per-Tenant Token &amp; Cost Telemetry</div>
            ${tenantHtml}
        `;

        connPanel.innerHTML = (connData.connectors || []).map(c => `
            <div class="ontology-card" style="display:flex; justify-content:space-between; align-items:center;">
                <div>
                    <strong style="color:#93c5fd;">${c.name}</strong>
                    <span style="margin-left:6px; font-size:0.72rem; color:#fcd34d;">[${c.type} / ${c.dialect}]</span>
                </div>
                <span style="font-size:0.72rem; color:${c.configured ? '#4ade80' : '#94a3b8'};">
                    ${c.driver} (${c.driver_installed ? 'installed' : 'stub'})
                </span>
            </div>
        `).join("");
    } catch (err) {
        telPanel.innerHTML = `<span style="color:#f87171;">Failed to load AI Ops: ${err.message}</span>`;
    }
}

async function registerConnectorUI() {
    const name = (document.getElementById("connector-name-input")?.value || "").trim();
    const connType = document.getElementById("connector-type-select")?.value || "postgresql";
    const uri = (document.getElementById("connector-uri-input")?.value || "").trim();
    if (!name || !uri) return;
    try {
        const headers = getAuthHeaders();
        headers["Content-Type"] = "application/json";
        const res = await fetch(`${API_BASE}/config/connectors`, {
            method: "POST",
            headers: headers,
            body: JSON.stringify({ name, conn_type: connType, uri })
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        document.getElementById("connector-name-input").value = "";
        document.getElementById("connector-uri-input").value = "";
        loadAIOpsUI();
    } catch (err) {
        alert("Failed to register connector: " + err.message);
    }
}


function connectDashboardWS(dashboardId) {
    const statusEl = document.getElementById("dashboard-ws-status");
    if (!dashboardId) return;
    if (window.__dashWS && window.__dashWS.__dashId === dashboardId && window.__dashWS.readyState <= 1) {
        return;
    }
    if (window.__dashWS) {
        window.__dashWS.close();
    }
    try {
        const wsBase = API_BASE.replace(/^http/, "ws").replace(/\/api$/, "");
        const ws = new WebSocket(`${wsBase}/ws/dashboards/${dashboardId}`);
        ws.__dashId = dashboardId;
        ws.onopen = () => {
            if (statusEl) statusEl.innerHTML = `<i class="fa-solid fa-circle" style="font-size:0.55rem;"></i> Live Sync`;
        };
        ws.onmessage = (evt) => {
            try {
                const msg = JSON.parse(evt.data);
                if (msg.event === "connected" && statusEl) {
                    statusEl.innerHTML = `<i class="fa-solid fa-circle" style="font-size:0.55rem;"></i> Live Sync (${msg.viewers || 1})`;
                } else if (["widget_added", "widget_removed", "dashboard_refreshed", "visibility_changed"].includes(msg.event)) {
                    loadDashboardsUI();
                }
            } catch (_) {}
        };
        ws.onclose = () => {
            if (statusEl) statusEl.textContent = "";
        };
        window.__dashWS = ws;
    } catch (e) {
        console.warn("Dashboard WS unavailable:", e);
    }
}

async function updateDashboardVisibilityUI() {
    const sel = document.getElementById("dashboard-select");
    const visSel = document.getElementById("dashboard-visibility-select");
    if (!sel || !visSel || !sel.value) return;
    try {
        const headers = getAuthHeaders();
        headers["Content-Type"] = "application/json";
        await fetch(`${API_BASE}/dashboards/${sel.value}/visibility`, {
            method: "PATCH",
            headers: headers,
            body: JSON.stringify({ visibility: visSel.value })
        });
    } catch (err) {
        console.warn("Failed to update visibility:", err);
    }
}

function shareDashboardLinkUI() {
    const sel = document.getElementById("dashboard-select");
    const btn = document.getElementById("share-dashboard-btn");
    if (!sel || !sel.value) return;
    const shareUrl = `${window.location.origin}${window.location.pathname}?dashboard_id=${sel.value}`;
    if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(shareUrl).catch(() => {});
    }
    if (btn) {
        const orig = btn.innerHTML;
        btn.innerHTML = `<i class="fa-solid fa-check"></i> Copied!`;
        setTimeout(() => { btn.innerHTML = orig; }, 2000);
    }
}
