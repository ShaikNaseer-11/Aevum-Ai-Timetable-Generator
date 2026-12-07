/* ═══════════════════════════════════════════════════════════
   AI TIMETABLE GENERATOR — Complete Frontend Application
   SPA Router, API Client, Page Renderers, Timetable Grid
   ═══════════════════════════════════════════════════════════ */

// ── Configuration ──
const API = '/api';
const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const TIME_SLOTS = [
    '10:00 - 11:00', '11:00 - 12:00', '12:00 - 01:00',
    '02:00 - 03:00', '03:00 - 04:00', '04:00 - 05:00', '05:00 - 06:00'
];
const SUBJECT_COLORS = [
    '#667eea', '#06b6d4', '#8b5cf6', '#10b981',
    '#f59e0b', '#ec4899', '#ef4444', '#22d3ee',
    '#a78bfa', '#34d399', '#fb923c', '#f472b6'
];

// ── State ──
let state = {
    page: 'dashboard',
    faculty: [],
    subjects: [],
    rooms: [],
    classes: [],
    timetables: [],
    currentTimetable: null,
    facultySubjects: [],
    classSubjects: [],
    stats: {},
    dataTab: 'faculty',
    settings: null
};


/* ═══════════════════════════════════════════════════════════
   API CLIENT
   ═══════════════════════════════════════════════════════════ */

async function api(endpoint, options = {}) {
    const url = `${API}${endpoint}`;
    const config = {
        headers: { 'Content-Type': 'application/json' },
        ...options,
    };
    if (config.body && typeof config.body === 'object') {
        config.body = JSON.stringify(config.body);
    }
    try {
        const res = await fetch(url, config);
        if (!res.ok) {
            const err = await res.json().catch(() => ({ detail: res.statusText }));
            throw new Error(err.detail || 'Request failed');
        }
        return await res.json();
    } catch (e) {
        console.error(`API Error [${endpoint}]:`, e);
        throw e;
    }
}

const API_METHODS = {
    getStats: () => api('/stats'),
    getFaculty: () => api('/faculty'),
    createFaculty: (data) => api('/faculty', { method: 'POST', body: data }),
    updateFaculty: (id, data) => api(`/faculty/${id}`, { method: 'PUT', body: data }),
    deleteFaculty: (id) => api(`/faculty/${id}`, { method: 'DELETE' }),
    getSubjects: () => api('/subjects'),
    createSubject: (data) => api('/subjects', { method: 'POST', body: data }),
    updateSubject: (id, data) => api(`/subjects/${id}`, { method: 'PUT', body: data }),
    deleteSubject: (id) => api(`/subjects/${id}`, { method: 'DELETE' }),
    getRooms: () => api('/rooms'),
    createRoom: (data) => api('/rooms', { method: 'POST', body: data }),
    updateRoom: (id, data) => api(`/rooms/${id}`, { method: 'PUT', body: data }),
    deleteRoom: (id) => api(`/rooms/${id}`, { method: 'DELETE' }),
    getClasses: () => api('/classes'),
    createClass: (data) => api('/classes', { method: 'POST', body: data }),
    updateClass: (id, data) => api(`/classes/${id}`, { method: 'PUT', body: data }),
    deleteClass: (id) => api(`/classes/${id}`, { method: 'DELETE' }),
    getFacultySubjects: () => api('/faculty-subjects'),
    createFacultySubject: (data) => api('/faculty-subjects', { method: 'POST', body: data }),
    updateFacultySubject: (id, data) => api(`/faculty-subjects/${id}`, { method: 'PUT', body: data }),
    deleteFacultySubject: (id) => api(`/faculty-subjects/${id}`, { method: 'DELETE' }),
    getClassSubjects: () => api('/class-subjects'),
    createClassSubject: (data) => api('/class-subjects', { method: 'POST', body: data }),
    updateClassSubject: (id, data) => api(`/class-subjects/${id}`, { method: 'PUT', body: data }),
    deleteClassSubject: (id) => api(`/class-subjects/${id}`, { method: 'DELETE' }),
    generateTimetable: (data) => api('/generate', { method: 'POST', body: data }),
    getTimetables: () => api('/timetables'),
    getTimetable: (id) => api(`/timetables/${id}`),
    deleteTimetable: (id) => api(`/timetables/${id}`, { method: 'DELETE' }),
    deleteAllTimetables: () => api('/timetables/all', { method: 'DELETE' }),
    getConflicts: (id) => api(`/timetables/${id}/conflicts`),
    getSettings: () => api('/settings'),
    saveSettings: (data) => api('/settings', { method: 'POST', body: data }),
};


/* ═══════════════════════════════════════════════════════════
   ROUTER
   ═══════════════════════════════════════════════════════════ */

function navigateTo(page) {
    state.page = page;
    document.querySelectorAll('.nav-link').forEach(link => {
        const isActive = link.dataset.page === page;
        link.classList.toggle('active', isActive);
        if (isActive) {
            link.setAttribute('aria-current', 'page');
        } else {
            link.removeAttribute('aria-current');
        }
    });
    renderPage(page);
}

function navigateToDataTab(tab) {
    state.dataTab = tab;
    navigateTo('data');
}

async function renderPage(page) {
    const container = document.getElementById('page-container');
    container.innerHTML = '<div class="page-loader"><div class="loader-spinner"></div><p>Loading...</p></div>';
    container.style.animation = 'none';
    void container.offsetHeight;
    container.style.animation = 'fadeInUp 0.4s ease';

    try {
        switch (page) {
            case 'dashboard': await renderDashboard(container); break;
            case 'data': await renderDataManagement(container); break;
            case 'generate': await renderGenerate(container); break;
            case 'timetable': await renderTimetable(container); break;
            case 'conflicts': await renderConflicts(container); break;
            case 'export': await renderExport(container); break;
            case 'settings':
                container.innerHTML = `
                    <div class="page-header">
                        <h2>⚙️ Settings</h2>
                        <p>Configure default timetable active weekdays and period timing slots</p>
                    </div>
                    <div id="settings-page-content"></div>
                `;
                await renderSettingsTab(document.getElementById('settings-page-content'));
                break;
            default: container.innerHTML = '<p>Page not found</p>';
        }
    } catch (e) {
        container.innerHTML = `<div class="empty-state"><p>Error loading page: ${escapeHtml(e.message)}</p><button type="button" class="btn btn-secondary mt-2" data-action="retry-page" data-page="${escapeHtml(page)}">Retry</button></div>`;
    }
}


/* ═══════════════════════════════════════════════════════════
   DASHBOARD PAGE
   ═══════════════════════════════════════════════════════════ */

async function renderDashboard(container) {
    const [stats, timetables] = await Promise.all([
        API_METHODS.getStats(),
        API_METHODS.getTimetables()
    ]);
    state.stats = stats;
    state.timetables = timetables;

    container.innerHTML = `
        <div class="page-header" style="display:none;">
            <h2>📊 Dashboard</h2>
            <p>AI Timetable Generation System — Overview & Quick Actions</p>
        </div>
 
        <div class="stats-grid">
            <div class="stat-card indigo" role="button" tabindex="0" aria-label="Faculty Members: ${stats.total_faculty}. Manage faculty" style="cursor:pointer;" data-nav-tab="faculty">
                <div class="stat-icon" aria-hidden="true"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"></path><circle cx="9" cy="7" r="4"></circle><path d="M23 21v-2a4 4 0 0 0-3-3.87"></path><path d="M16 3.13a4 4 0 0 1 0 7.75"></path></svg></div>
                <div class="stat-value">${stats.total_faculty}</div>
                <div class="stat-label">Faculty Members</div>
            </div>
            <div class="stat-card cyan" role="button" tabindex="0" aria-label="Subjects: ${stats.total_subjects}. Manage subjects" style="cursor:pointer;" data-nav-tab="subjects">
                <div class="stat-icon" aria-hidden="true"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"></path><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"></path></svg></div>
                <div class="stat-value">${stats.total_subjects}</div>
                <div class="stat-label">Subjects</div>
            </div>
            <div class="stat-card emerald" role="button" tabindex="0" aria-label="Rooms: ${stats.total_rooms}. Manage rooms" style="cursor:pointer;" data-nav-tab="rooms">
                <div class="stat-icon" aria-hidden="true"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="2" width="16" height="20" rx="2" ry="2"></rect><line x1="9" y1="22" x2="9" y2="16"></line><line x1="15" y1="22" x2="15" y2="16"></line><line x1="9" y1="16" x2="15" y2="16"></line><path d="M9 6h6M9 10h6"></path></svg></div>
                <div class="stat-value">${stats.total_rooms}</div>
                <div class="stat-label">Rooms</div>
            </div>
            <div class="stat-card amber" role="button" tabindex="0" aria-label="Classes: ${stats.total_classes}. Manage classes" style="cursor:pointer;" data-nav-tab="classes">
                <div class="stat-icon" aria-hidden="true"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 10v6M2 10l10-5 10 5-10 5z"></path><path d="M6 12v5c0 2 2 3 6 3s6-1 6-3v-5"></path></svg></div>
                <div class="stat-value">${stats.total_classes}</div>
                <div class="stat-label">Classes</div>
            </div>
            <div class="stat-card rose" role="button" tabindex="0" aria-label="Generated Timetables: ${stats.total_timetables}. View timetables" style="cursor:pointer;" data-nav="timetable">
                <div class="stat-icon" aria-hidden="true"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"></rect><line x1="16" y1="2" x2="16" y2="6"></line><line x1="8" y1="2" x2="8" y2="6"></line><line x1="3" y1="10" x2="21" y2="10"></line></svg></div>
                <div class="stat-value">${stats.total_timetables}</div>
                <div class="stat-label">Generated Timetables</div>
            </div>
            <div class="stat-card purple" role="button" tabindex="0" aria-label="Assignments: ${stats.total_assignments}. Manage assignments" style="cursor:pointer;" data-nav-tab="faculty-subjects">
                <div class="stat-icon" aria-hidden="true"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"></path><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"></path></svg></div>
                <div class="stat-value">${stats.total_assignments}</div>
                <div class="stat-label">Assignments</div>
            </div>
        </div>
 
        <div class="dashboard-grid">
            <div class="card">
                <div class="card-header">
                    <h3>⚡ Quick Actions</h3>
                </div>
                <div class="card-body">
                    <button type="button" class="btn btn-primary btn-lg w-full mb-2" data-nav="generate" id="quick-generate-btn" style="justify-content: space-between;">
                        <div style="display: flex; align-items: center; gap: 8px;">
                            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"></rect><line x1="16" y1="2" x2="16" y2="6"></line><line x1="8" y1="2" x2="8" y2="6"></line><line x1="3" y1="10" x2="21" y2="10"></line></svg>
                            <span>Generate New Timetable</span>
                        </div>
                        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg>
                    </button>
                    <button type="button" class="btn btn-secondary w-full mb-2" data-nav="data" style="justify-content: space-between; background: #ffffff; border: 1px solid var(--border-subtle); color: var(--text-primary); border-radius: 50px; padding: 12px 20px;">
                        <div style="display: flex; align-items: center; gap: 8px;">
                            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"></path><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"></path></svg>
                            <span>Manage Data</span>
                        </div>
                        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 18 15 12 9 6"></polyline></svg>
                    </button>
                    <button type="button" class="btn btn-secondary w-full" data-nav="timetable" style="justify-content: space-between; background: #ffffff; border: 1px solid var(--border-subtle); color: var(--text-primary); border-radius: 50px; padding: 12px 20px;">
                        <div style="display: flex; align-items: center; gap: 8px;">
                            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"></rect><line x1="16" y1="2" x2="16" y2="6"></line><line x1="8" y1="2" x2="8" y2="6"></line><line x1="3" y1="10" x2="21" y2="10"></line></svg>
                            <span>View Timetables</span>
                        </div>
                        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 18 15 12 9 6"></polyline></svg>
                    </button>
                </div>
            </div>
            <div class="card">
                <div class="card-header">
                    <h3>📋 Recent Timetables</h3>
                </div>
                <div class="card-body">
                    ${timetables.length === 0 ? `
                        <div class="empty-state" style="padding: 24px 0;">
                            <p>No timetables generated yet</p>
                            <p class="text-sm text-muted">Click "Generate" to create your first timetable</p>
                        </div>
                    ` : timetables.slice(0, 5).map(tt => `
                        <div class="recent-item" role="button" tabindex="0" aria-label="View timetable ${escapeHtml(tt.name)}" style="cursor:pointer;" data-action="view-timetable" data-id="${tt.id}">
                            <div class="recent-info">
                                <h4>${escapeHtml(tt.name)}</h4>
                                <p>${escapeHtml(tt.created_at)} • ${tt.entry_count} entries</p>
                            </div>
                            <div class="recent-score">${tt.fitness_score.toFixed(1)}%</div>
                        </div>
                    `).join('')}
                </div>
            </div>
        </div>

        <div class="card mt-3">
            <div class="card-header">
                <h3>ℹ️ System Information</h3>
            </div>
            <div class="card-body">
                <div class="form-row" style="grid-template-columns: repeat(3, 1fr);">
                    <div>
                        <p class="text-sm text-muted">Theory Subjects</p>
                        <p style="font-weight:600;">${stats.theory_subjects}</p>
                    </div>
                    <div>
                        <p class="text-sm text-muted">Lab / Project Subjects</p>
                        <p style="font-weight:600;">${stats.lab_subjects}</p>
                    </div>
                    <div>
                        <p class="text-sm text-muted">Lab Rooms</p>
                        <p style="font-weight:600;">${stats.lab_rooms}</p>
                    </div>
                </div>
            </div>
        </div>
    `;
}

async function viewTimetableById(id) {
    state.currentTimetable = await API_METHODS.getTimetable(id);
    navigateTo('timetable');
}


/* ═══════════════════════════════════════════════════════════
   DATA MANAGEMENT PAGE
   ═══════════════════════════════════════════════════════════ */

async function renderDataManagement(container) {
    const [faculty, subjects, rooms, classes, fs, cs] = await Promise.all([
        API_METHODS.getFaculty(),
        API_METHODS.getSubjects(),
        API_METHODS.getRooms(),
        API_METHODS.getClasses(),
        API_METHODS.getFacultySubjects(),
        API_METHODS.getClassSubjects(),
    ]);
    state.faculty = faculty;
    state.subjects = subjects;
    state.rooms = rooms;
    state.classes = classes;
    state.facultySubjects = fs;
    state.classSubjects = cs;

    container.innerHTML = `
        <div class="page-header">
            <h2>📝 Data Management</h2>
            <p>Manage faculty, subjects, rooms, classes, and their assignments</p>
        </div>

        <div class="tabs" id="data-tabs" role="tablist" aria-label="Data management categories">
            <button type="button" role="tab" aria-selected="${state.dataTab === 'faculty'}" class="tab-btn ${state.dataTab === 'faculty' ? 'active' : ''}" data-switch-tab="faculty">👨‍🏫 Faculty (${faculty.length})</button>
            <button type="button" role="tab" aria-selected="${state.dataTab === 'subjects'}" class="tab-btn ${state.dataTab === 'subjects' ? 'active' : ''}" data-switch-tab="subjects">📚 Subjects (${subjects.length})</button>
            <button type="button" role="tab" aria-selected="${state.dataTab === 'rooms'}" class="tab-btn ${state.dataTab === 'rooms' ? 'active' : ''}" data-switch-tab="rooms">🏫 Rooms (${rooms.length})</button>
            <button type="button" role="tab" aria-selected="${state.dataTab === 'classes'}" class="tab-btn ${state.dataTab === 'classes' ? 'active' : ''}" data-switch-tab="classes">🎓 Classes (${classes.length})</button>
            <button type="button" role="tab" aria-selected="${state.dataTab === 'faculty-subjects'}" class="tab-btn ${state.dataTab === 'faculty-subjects' ? 'active' : ''}" data-switch-tab="faculty-subjects">🔗 Faculty–Subject (${fs.length})</button>
            <button type="button" role="tab" aria-selected="${state.dataTab === 'class-subjects'}" class="tab-btn ${state.dataTab === 'class-subjects' ? 'active' : ''}" data-switch-tab="class-subjects">📎 Class–Subject (${cs.length})</button>
            <button type="button" role="tab" aria-selected="${state.dataTab === 'settings'}" class="tab-btn ${state.dataTab === 'settings' ? 'active' : ''}" data-switch-tab="settings">⚙️ Timings & Days</button>
        </div>

        <div id="data-tab-content" role="tabpanel"></div>
    `;

    switchDataTab(state.dataTab);
}

function switchDataTab(tab) {
    state.dataTab = tab;
    const tabs = ['faculty', 'subjects', 'rooms', 'classes', 'faculty-subjects', 'class-subjects', 'settings'];
    document.querySelectorAll('#data-tabs .tab-btn').forEach((btn, i) => {
        const isActive = tabs[i] === tab;
        btn.classList.toggle('active', isActive);
        btn.setAttribute('aria-selected', isActive ? 'true' : 'false');
    });
    const content = document.getElementById('data-tab-content');
    if (!content) return;

    switch (tab) {
        case 'faculty': renderFacultyTab(content); break;
        case 'subjects': renderSubjectsTab(content); break;
        case 'rooms': renderRoomsTab(content); break;
        case 'classes': renderClassesTab(content); break;
        case 'faculty-subjects': renderFacultySubjectsTab(content); break;
        case 'class-subjects': renderClassSubjectsTab(content); break;
        case 'settings': renderSettingsTab(content); break;
    }
}

// ── Faculty Tab ──
function renderFacultyTab(el) {
    el.innerHTML = `
        <div class="card">
            <div class="card-header">
                <h3>Faculty Members</h3>
                <button type="button" class="btn btn-primary btn-sm" data-action="open-faculty-modal">+ Add Faculty</button>
            </div>
            <div class="card-body">
                <div class="data-table-wrapper">
                    <table class="data-table">
                        <thead>
                            <tr><th>Code</th><th>Name</th><th>Department</th><th>Designation</th><th>Max Hrs/Day</th><th>Actions</th></tr>
                        </thead>
                        <tbody>
                            ${state.faculty.map(f => `
                                <tr>
                                    <td><strong>${escapeHtml(f.code)}</strong></td>
                                    <td>${escapeHtml(f.name)}</td>
                                    <td>${escapeHtml(f.department)}</td>
                                    <td>${escapeHtml(f.designation)}</td>
                                    <td>${f.max_hours_per_day}</td>
                                    <td class="action-btns">
                                        <button type="button" class="btn btn-ghost btn-sm" aria-label="Edit ${escapeHtml(f.name)}" title="Edit" data-action="open-faculty-modal" data-id="${f.id}">✏️</button>
                                        <button type="button" class="btn btn-ghost btn-sm" aria-label="Delete ${escapeHtml(f.name)}" title="Delete" data-action="delete-entity" data-entity="faculty" data-id="${f.id}">🗑️</button>
                                    </td>
                                </tr>
                            `).join('')}
                        </tbody>
                    </table>
                    ${state.faculty.length === 0 ? '<div class="empty-state"><p>No faculty added yet</p></div>' : ''}
                </div>
            </div>
        </div>
    `;
}

// ── Subjects Tab ──
function renderSubjectsTab(el) {
    el.innerHTML = `
        <div class="card">
            <div class="card-header">
                <h3>Subjects / Courses</h3>
                <button type="button" class="btn btn-primary btn-sm" data-action="open-subject-modal">+ Add Subject</button>
            </div>
            <div class="card-body">
                <div class="data-table-wrapper">
                    <table class="data-table">
                        <thead>
                            <tr><th>Code</th><th>Name</th><th>Type</th><th>Hrs/Week</th><th>Hrs/Day</th><th>Color</th><th>Actions</th></tr>
                        </thead>
                        <tbody>
                            ${state.subjects.map(s => `
                                <tr>
                                    <td><strong>${escapeHtml(s.code)}</strong></td>
                                    <td>${escapeHtml(s.name)}</td>
                                    <td><span class="badge badge-${s.subject_type}">${s.subject_type}</span></td>
                                    <td>${s.hours_per_week}</td>
                                    <td>${s.hours_per_day || 2}</td>
                                    <td><span class="color-dot" style="background:${s.color};"></span>${s.color}</td>
                                    <td class="action-btns">
                                        <button type="button" class="btn btn-ghost btn-sm" aria-label="Edit ${escapeHtml(s.name)}" title="Edit" data-action="open-subject-modal" data-id="${s.id}">✏️</button>
                                        <button type="button" class="btn btn-ghost btn-sm" aria-label="Delete ${escapeHtml(s.name)}" title="Delete" data-action="delete-entity" data-entity="subjects" data-id="${s.id}">🗑️</button>
                                    </td>
                                </tr>
                            `).join('')}
                        </tbody>
                    </table>
                    ${state.subjects.length === 0 ? '<div class="empty-state"><p>No subjects added yet</p></div>' : ''}
                </div>
            </div>
        </div>
    `;
}

// ── Rooms Tab ──
function getRoomRestrictionsText(r) {
    const parts = [];
    if (r.assigned_classes) {
        const assignedIds = r.assigned_classes.split(',').map(x => parseInt(x.trim())).filter(Boolean);
        const names = assignedIds.map(id => {
            const cls = state.classes.find(c => c.id === id);
            return cls ? cls.name : `Class ${id}`;
        });
        if (names.length > 0) {
            parts.push(`Restricted to: <strong>${names.join(', ')}</strong>`);
        }
    }
    if (r.is_lab) {
        if (r.belongs_to_class_id) {
            const cls = state.classes.find(c => c.id === r.belongs_to_class_id);
            parts.push(`Belongs to: <strong>${cls ? cls.name : `Class ${r.belongs_to_class_id}`}</strong>`);
        }
        if (r.associated_subject_id) {
            const sub = state.subjects.find(s => s.id === r.associated_subject_id);
            parts.push(`Subject: <strong>${sub ? sub.name : `Subject ${r.associated_subject_id}`}</strong>`);
        }
    }
    return parts.length > 0 ? parts.join('<br>') : '<span class="text-muted" style="font-size:0.8rem; font-style:italic;">None (All Classes/Subjects)</span>';
}

function renderRoomsTab(el) {
    el.innerHTML = `
        <div class="card">
            <div class="card-header">
                <h3>Rooms & Labs</h3>
                <button type="button" class="btn btn-primary btn-sm" data-action="open-room-modal">+ Add Room</button>
            </div>
            <div class="card-body">
                <div class="data-table-wrapper">
                    <table class="data-table">
                        <thead>
                            <tr><th>Name</th><th>Building</th><th>Capacity</th><th>Type</th><th>Restrictions</th><th>Actions</th></tr>
                        </thead>
                        <tbody>
                            ${state.rooms.map(r => `
                                <tr>
                                    <td><strong>${escapeHtml(r.name)}</strong></td>
                                    <td>${escapeHtml(r.building)}</td>
                                    <td>${r.capacity}</td>
                                    <td><span class="badge ${r.is_lab ? 'badge-lab' : 'badge-theory'}">${r.is_lab ? 'Lab' : 'Classroom'}</span></td>
                                    <td style="font-size: 0.85rem; line-height: 1.4;">${getRoomRestrictionsText(r)}</td>
                                    <td class="action-btns">
                                        <button type="button" class="btn btn-ghost btn-sm" aria-label="Edit ${escapeHtml(r.name)}" title="Edit" data-action="open-room-modal" data-id="${r.id}">✏️</button>
                                        <button type="button" class="btn btn-ghost btn-sm" aria-label="Delete ${escapeHtml(r.name)}" title="Delete" data-action="delete-entity" data-entity="rooms" data-id="${r.id}">🗑️</button>
                                    </td>
                                </tr>
                            `).join('')}
                        </tbody>
                    </table>
                    ${state.rooms.length === 0 ? '<div class="empty-state"><p>No rooms added yet</p></div>' : ''}
                </div>
            </div>
        </div>
    `;
}

// ── Classes Tab ──
function renderClassesTab(el) {
    el.innerHTML = `
        <div class="card">
            <div class="card-header">
                <h3>Classes / Sections</h3>
                <button type="button" class="btn btn-primary btn-sm" data-action="open-class-modal">+ Add Class</button>
            </div>
            <div class="card-body">
                <div class="data-table-wrapper">
                    <table class="data-table">
                        <thead>
                            <tr><th>Name</th><th>Branch</th><th>Semester</th><th>Students</th><th>Actions</th></tr>
                        </thead>
                        <tbody>
                            ${state.classes.map(c => `
                                <tr>
                                    <td><strong>${escapeHtml(c.name)}</strong></td>
                                    <td>${escapeHtml(c.branch)}</td>
                                    <td>${c.semester}</td>
                                    <td>${c.student_count}</td>
                                    <td class="action-btns">
                                        <button type="button" class="btn btn-ghost btn-sm" aria-label="Edit ${escapeHtml(c.name)}" title="Edit" data-action="open-class-modal" data-id="${c.id}">✏️</button>
                                        <button type="button" class="btn btn-ghost btn-sm" aria-label="Delete ${escapeHtml(c.name)}" title="Delete" data-action="delete-entity" data-entity="classes" data-id="${c.id}">🗑️</button>
                                    </td>
                                </tr>
                            `).join('')}
                        </tbody>
                    </table>
                    ${state.classes.length === 0 ? '<div class="empty-state"><p>No classes added yet</p></div>' : ''}
                </div>
            </div>
        </div>
    `;
}

// ── Faculty-Subject Assignments Tab ──
function renderFacultySubjectsTab(el) {
    el.innerHTML = `
        <div class="card">
            <div class="card-header">
                <h3>Faculty ↔ Subject Assignments</h3>
                <button type="button" class="btn btn-primary btn-sm" data-action="open-fs-modal">+ Assign Faculty</button>
            </div>
            <div class="card-body">
                <div class="data-table-wrapper">
                    <table class="data-table">
                        <thead>
                            <tr><th>Faculty</th><th>Code</th><th>Subject</th><th>Subject Code</th><th>Class Section</th><th>Preferred Slot</th><th>Actions</th></tr>
                        </thead>
                        <tbody>
                            ${state.facultySubjects.map(a => {
                                let slotText = 'None';
                                const prefType = a.preference_type || 'none';
                                if (prefType === 'morning') {
                                    const dayName = (a.preferred_day !== null && a.preferred_day !== undefined) ? (DAYS[a.preferred_day] || `Day ${a.preferred_day + 1}`) : '';
                                    slotText = dayName ? `${dayName} Morning` : 'Morning Session';
                                } else if (prefType === 'afternoon') {
                                    const dayName = (a.preferred_day !== null && a.preferred_day !== undefined) ? (DAYS[a.preferred_day] || `Day ${a.preferred_day + 1}`) : '';
                                    slotText = dayName ? `${dayName} Afternoon` : 'Afternoon Session';
                                } else if (prefType === 'specific') {
                                    if (a.preferred_day !== null && a.preferred_day !== undefined && a.preferred_period !== null && a.preferred_period !== undefined) {
                                        const dayName = DAYS[a.preferred_day] || `Day ${a.preferred_day + 1}`;
                                        const periodTiming = TIME_SLOTS[a.preferred_period] ? ` (${TIME_SLOTS[a.preferred_period]})` : '';
                                        slotText = `${dayName}, Period ${a.preferred_period + 1}${periodTiming}`;
                                    } else if (a.preferred_day !== null && a.preferred_day !== undefined) {
                                        const dayName = DAYS[a.preferred_day] || `Day ${a.preferred_day + 1}`;
                                        slotText = `${dayName}`;
                                    } else if (a.preferred_period !== null && a.preferred_period !== undefined) {
                                        const periodTiming = TIME_SLOTS[a.preferred_period] ? ` (${TIME_SLOTS[a.preferred_period]})` : '';
                                        slotText = `Period ${a.preferred_period + 1}${periodTiming}`;
                                    }
                                }
                                return `
                                <tr>
                                    <td>${escapeHtml(a.faculty_name || '')}</td>
                                    <td><strong>${escapeHtml(a.faculty_code || '')}</strong></td>
                                    <td>${escapeHtml(a.subject_name || '')}</td>
                                    <td>${escapeHtml(a.subject_code || '')}</td>
                                    <td><span class="badge badge-theory">${escapeHtml(a.class_name || 'All Classes')}</span></td>
                                    <td><span class="badge badge-project">${escapeHtml(slotText)}</span></td>
                                    <td class="action-btns">
                                        <button type="button" class="btn btn-ghost btn-sm" aria-label="Edit assignment for ${escapeHtml(a.faculty_name || '')} and ${escapeHtml(a.subject_name || '')}" title="Edit" data-action="open-fs-modal" data-id="${a.id}">✏️</button>
                                        <button type="button" class="btn btn-ghost btn-sm" aria-label="Delete assignment for ${escapeHtml(a.faculty_name || '')} and ${escapeHtml(a.subject_name || '')}" title="Delete" data-action="delete-fs" data-id="${a.id}">🗑️</button>
                                    </td>
                                </tr>
                                `;
                            }).join('')}
                        </tbody>
                    </table>
                    ${state.facultySubjects.length === 0 ? '<div class="empty-state"><p>No assignments yet</p></div>' : ''}
                </div>
            </div>
        </div>
    `;
}

// ── Class-Subject Assignments Tab ──
function renderClassSubjectsTab(el) {
    el.innerHTML = `
        <div class="card">
            <div class="card-header">
                <h3>Class ↔ Subject Assignments</h3>
                <button type="button" class="btn btn-primary btn-sm" data-action="open-cs-modal">+ Assign Subject</button>
            </div>
            <div class="card-body">
                <div class="data-table-wrapper">
                    <table class="data-table">
                        <thead>
                            <tr><th>Class</th><th>Subject</th><th>Code</th><th>Hrs/Week</th><th>Actions</th></tr>
                        </thead>
                        <tbody>
                            ${state.classSubjects.map(a => `
                                <tr>
                                    <td><strong>${escapeHtml(a.class_name || '')}</strong></td>
                                    <td>${escapeHtml(a.subject_name || '')}</td>
                                    <td>${escapeHtml(a.subject_code || '')}</td>
                                    <td>${a.hours_per_week}</td>
                                    <td class="action-btns">
                                        <button type="button" class="btn btn-ghost btn-sm" aria-label="Edit assignment for ${escapeHtml(a.class_name || '')} and ${escapeHtml(a.subject_name || '')}" title="Edit" data-action="open-cs-modal" data-id="${a.id}">✏️</button>
                                        <button type="button" class="btn btn-ghost btn-sm" aria-label="Delete assignment for ${escapeHtml(a.class_name || '')} and ${escapeHtml(a.subject_name || '')}" title="Delete" data-action="delete-cs" data-id="${a.id}">🗑️</button>
                                    </td>
                                </tr>
                            `).join('')}
                        </tbody>
                    </table>
                    ${state.classSubjects.length === 0 ? '<div class="empty-state"><p>No assignments yet</p></div>' : ''}
                </div>
            </div>
        </div>
    `;
}


/* ═══════════════════════════════════════════════════════════
   MODALS — CRUD FORMS
   ═══════════════════════════════════════════════════════════ */

let lastFocusedElement = null;

function openModal(title, bodyHtml) {
    lastFocusedElement = document.activeElement;
    const overlay = document.getElementById('modal-overlay');
    document.getElementById('modal-title').textContent = title;
    document.getElementById('modal-body').innerHTML = bodyHtml;
    overlay.classList.remove('hidden');
    overlay.setAttribute('aria-hidden', 'false');

    const focusable = overlay.querySelector('input, select, textarea, button:not(.modal-close), [tabindex]:not([tabindex="-1"])') || overlay.querySelector('.modal-close');
    if (focusable) focusable.focus();
}

function closeModal(event) {
    const overlay = document.getElementById('modal-overlay');
    if (event && event.target !== overlay) return;
    overlay.classList.add('hidden');
    overlay.setAttribute('aria-hidden', 'true');
    if (lastFocusedElement && typeof lastFocusedElement.focus === 'function') {
        lastFocusedElement.focus();
        lastFocusedElement = null;
    }
}

document.addEventListener('keydown', (e) => {
    const overlay = document.getElementById('modal-overlay');
    if (!overlay || overlay.classList.contains('hidden')) return;
    if (e.key === 'Escape') {
        e.preventDefault();
        closeModal();
        return;
    }
    if (e.key === 'Tab') {
        const focusables = overlay.querySelectorAll('button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [href], [tabindex]:not([tabindex="-1"])');
        if (focusables.length === 0) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (e.shiftKey && document.activeElement === first) {
            e.preventDefault();
            last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
            e.preventDefault();
            first.focus();
        }
    }
});

// ── Faculty Modal ──
function openFacultyModal(id) {
    const f = id ? state.faculty.find(x => x.id === id) : null;
    openModal(f ? 'Edit Faculty' : 'Add Faculty', `
        <form data-form="faculty" data-id="${id || ''}">
            <div class="form-row">
                <div class="form-group">
                    <label class="form-label" for="f-name">Name *</label>
                    <input class="form-input" id="f-name" value="${f ? escapeHtml(f.name) : ''}" required placeholder="Dr. John Smith">
                </div>
                <div class="form-group">
                    <label class="form-label" for="f-code">Code *</label>
                    <input class="form-input" id="f-code" value="${f ? escapeHtml(f.code) : ''}" required placeholder="JS" maxlength="10">
                </div>
            </div>
            <div class="form-row">
                <div class="form-group">
                    <label class="form-label" for="f-dept">Department</label>
                    <input class="form-input" id="f-dept" value="${f ? escapeHtml(f.department) : 'Centre for AI'}" placeholder="Centre for AI">
                </div>
                <div class="form-group">
                    <label class="form-label" for="f-desig">Designation</label>
                    <input class="form-input" id="f-desig" value="${f ? escapeHtml(f.designation) : 'Assistant Professor'}" placeholder="Assistant Professor">
                </div>
            </div>
            <div class="form-row">
                <div class="form-group">
                    <label class="form-label" for="f-maxhrs">Max Hours/Day</label>
                    <input class="form-input" type="number" id="f-maxhrs" value="${f ? f.max_hours_per_day : 6}" min="1" max="10">
                </div>
                <div class="form-group">
                    <label class="form-label" for="f-email">Email</label>
                    <input class="form-input" type="email" id="f-email" value="${f ? escapeHtml(f.email) : ''}" placeholder="email@university.edu">
                </div>
            </div>
            <div class="flex justify-between mt-2">
                <button type="button" class="btn btn-ghost" data-action="close-modal">Cancel</button>
                <button type="submit" class="btn btn-primary">${f ? 'Update' : 'Add'} Faculty</button>
            </div>
        </form>
    `);
}

async function saveFaculty(e, id) {
    e.preventDefault();
    const data = {
        name: document.getElementById('f-name').value,
        code: document.getElementById('f-code').value.toUpperCase(),
        department: document.getElementById('f-dept').value,
        designation: document.getElementById('f-desig').value,
        max_hours_per_day: parseInt(document.getElementById('f-maxhrs').value),
        email: document.getElementById('f-email').value,
    };
    try {
        if (id) await API_METHODS.updateFaculty(id, data);
        else await API_METHODS.createFaculty(data);
        closeModal();
        showToast(id ? 'Faculty updated' : 'Faculty added', 'success');
        await renderDataManagement(document.getElementById('page-container'));
    } catch (err) { showToast(err.message, 'error'); }
}

// ── Subject Modal ──
function openSubjectModal(id) {
    const s = id ? state.subjects.find(x => x.id === id) : null;
    openModal(s ? 'Edit Subject' : 'Add Subject', `
        <form data-form="subject" data-id="${id || ''}">
            <div class="form-row">
                <div class="form-group">
                    <label class="form-label" for="s-name">Name *</label>
                    <input class="form-input" id="s-name" value="${s ? escapeHtml(s.name) : ''}" required placeholder="Machine Learning">
                </div>
                <div class="form-group">
                    <label class="form-label" for="s-code">Code *</label>
                    <input class="form-input" id="s-code" value="${s ? escapeHtml(s.code) : ''}" required placeholder="CS401">
                </div>
            </div>
            <div class="form-row" style="grid-template-columns: repeat(3, 1fr);">
                <div class="form-group">
                    <label class="form-label" for="s-type">Type</label>
                    <select class="form-select" id="s-type">
                        <option value="theory" ${s?.subject_type === 'theory' ? 'selected' : ''}>Theory</option>
                        <option value="lab" ${s?.subject_type === 'lab' ? 'selected' : ''}>Lab</option>
                        <option value="project" ${s?.subject_type === 'project' ? 'selected' : ''}>Project</option>
                    </select>
                </div>
                <div class="form-group">
                    <label class="form-label" for="s-hrs">Hours/Week</label>
                    <input class="form-input" type="number" id="s-hrs" value="${s ? s.hours_per_week : 3}" min="1" max="50">
                </div>
                <div class="form-group">
                    <label class="form-label" for="s-hrs-day">Hours/Day</label>
                    <input class="form-input" type="number" id="s-hrs-day" value="${s ? (s.hours_per_day || 2) : 2}" min="1">
                </div>
            </div>
            <div class="form-group">
                <label class="form-label" for="s-color">Color</label>
                <div class="color-picker-wrapper">
                     <input type="color" id="s-color" value="${s ? escapeHtml(s.color) : SUBJECT_COLORS[Math.floor(Math.random() * SUBJECT_COLORS.length)]}">
                     <span class="text-sm text-muted">Pick a display color for the timetable grid</span>
                </div>
            </div>
            <div class="flex justify-between mt-2">
                <button type="button" class="btn btn-ghost" data-action="close-modal">Cancel</button>
                <button type="submit" class="btn btn-primary">${s ? 'Update' : 'Add'} Subject</button>
            </div>
        </form>
    `);
}

async function saveSubject(e, id) {
    e.preventDefault();
    const data = {
        name: document.getElementById('s-name').value,
        code: document.getElementById('s-code').value,
        subject_type: document.getElementById('s-type').value,
        hours_per_week: parseInt(document.getElementById('s-hrs').value),
        hours_per_day: parseInt(document.getElementById('s-hrs-day').value),
        color: document.getElementById('s-color').value,
    };
    try {
        if (id) await API_METHODS.updateSubject(id, data);
        else await API_METHODS.createSubject(data);
        closeModal();
        showToast(id ? 'Subject updated' : 'Subject added', 'success');
        await renderDataManagement(document.getElementById('page-container'));
    } catch (err) { showToast(err.message, 'error'); }
}

// ── Room Modal ──
function openRoomModal(id) {
    const r = id ? state.rooms.find(x => x.id === id) : null;
    openModal(r ? 'Edit Room' : 'Add Room', `
        <form data-form="room" data-id="${id || ''}">
            <div class="form-row">
                <div class="form-group">
                    <label class="form-label" for="r-name">Name *</label>
                    <input class="form-input" id="r-name" value="${r ? escapeHtml(r.name) : ''}" required placeholder="M101">
                </div>
                <div class="form-group">
                    <label class="form-label" for="r-building">Building</label>
                    <input class="form-input" id="r-building" value="${r ? escapeHtml(r.building) : 'New Academic Block'}" placeholder="Main Block">
                </div>
            </div>
            <div class="form-row">
                <div class="form-group">
                    <label class="form-label" for="r-cap">Capacity</label>
                    <input class="form-input" type="number" id="r-cap" value="${r ? r.capacity : 60}" min="1">
                </div>
                <div class="form-group" style="display:flex;align-items:flex-end;">
                    <label class="form-check" for="r-lab">
                        <input type="checkbox" id="r-lab" ${r?.is_lab ? 'checked' : ''}>
                        <span>This is a Lab</span>
                    </label>
                </div>
            </div>
            
            <div class="form-group" style="margin-top: 12px;">
                <label class="form-label" for="r-assigned-classes">Assigned Classes (Restrict room to specific classes — leave empty for all)</label>
                <select class="form-select" id="r-assigned-classes" multiple style="height: 80px; padding: 4px;">
                    ${state.classes.map(c => {
                        const assignedIds = r?.assigned_classes ? r.assigned_classes.split(',').map(x => x.trim()) : [];
                        const isSelected = assignedIds.includes(c.id.toString()) ? 'selected' : '';
                        return `<option value="${c.id}" ${isSelected}>${escapeHtml(c.name)} — ${escapeHtml(c.branch)}</option>`;
                    }).join('')}
                </select>
                <small class="text-muted" style="font-size:0.72rem; display:block; margin-top:2px;">Hold Ctrl (Win) or Cmd (Mac) to select multiple classes.</small>
            </div>

            <div id="lab-fields-container" style="display: ${r?.is_lab ? 'block' : 'none'}; border-top: 1px solid var(--border-color); padding-top: 12px; margin-top: 12px;">
                <h4 style="margin-bottom: 8px; font-size: 0.88rem; color: var(--accent-emerald);">🧪 Lab Constraints</h4>
                <div class="form-row">
                    <div class="form-group">
                        <label class="form-label" for="r-belongs-class">Belongs to Class</label>
                        <select class="form-select" id="r-belongs-class">
                            <option value="">Any Class</option>
                            ${state.classes.map(c => `<option value="${c.id}" ${r?.belongs_to_class_id === c.id ? 'selected' : ''}>${escapeHtml(c.name)}</option>`).join('')}
                        </select>
                    </div>
                    <div class="form-group">
                        <label class="form-label" for="r-assoc-subject">Associated Subject</label>
                        <select class="form-select" id="r-assoc-subject">
                            <option value="">Any Subject</option>
                            ${state.subjects.map(s => `<option value="${s.id}" ${r?.associated_subject_id === s.id ? 'selected' : ''}>${escapeHtml(s.name)} (${escapeHtml(s.code)})</option>`).join('')}
                        </select>
                    </div>
                </div>
            </div>

            <div class="flex justify-between mt-2" style="margin-top: 20px;">
                <button type="button" class="btn btn-ghost" data-action="close-modal">Cancel</button>
                <button type="submit" class="btn btn-primary">${r ? 'Update' : 'Add'} Room</button>
            </div>
        </form>
    `);
}

async function saveRoom(e, id) {
    e.preventDefault();
    const assignedSelect = document.getElementById('r-assigned-classes');
    const selectedClasses = Array.from(assignedSelect.selectedOptions).map(opt => opt.value).join(',');
    
    const is_lab = document.getElementById('r-lab').checked;
    const belongsClassVal = document.getElementById('r-belongs-class').value;
    const assocSubjectVal = document.getElementById('r-assoc-subject').value;

    const data = {
        name: document.getElementById('r-name').value,
        capacity: parseInt(document.getElementById('r-cap').value),
        is_lab: is_lab,
        building: document.getElementById('r-building').value,
        assigned_classes: selectedClasses || null,
        belongs_to_class_id: (is_lab && belongsClassVal) ? parseInt(belongsClassVal) : null,
        associated_subject_id: (is_lab && assocSubjectVal) ? parseInt(assocSubjectVal) : null
    };
    try {
        if (id) await API_METHODS.updateRoom(id, data);
        else await API_METHODS.createRoom(data);
        closeModal();
        showToast(id ? 'Room updated' : 'Room added', 'success');
        await renderDataManagement(document.getElementById('page-container'));
    } catch (err) { showToast(err.message, 'error'); }
}

// ── Class Modal ──
function openClassModal(id) {
    const c = id ? state.classes.find(x => x.id === id) : null;
    openModal(c ? 'Edit Class' : 'Add Class', `
        <form data-form="class" data-id="${id || ''}">
            <div class="form-row">
                <div class="form-group">
                    <label class="form-label" for="c-name">Name *</label>
                    <input class="form-input" id="c-name" value="${c ? escapeHtml(c.name) : ''}" required placeholder="CS-VI">
                </div>
                <div class="form-group">
                    <label class="form-label" for="c-branch">Branch *</label>
                    <input class="form-input" id="c-branch" value="${c ? escapeHtml(c.branch) : ''}" required placeholder="Computer Science">
                </div>
            </div>
            <div class="form-row">
                <div class="form-group">
                    <label class="form-label" for="c-sem">Semester</label>
                    <input class="form-input" type="number" id="c-sem" value="${c ? c.semester : 6}" min="1" max="8">
                </div>
                <div class="form-group">
                    <label class="form-label" for="c-students">Student Count</label>
                    <input class="form-input" type="number" id="c-students" value="${c ? c.student_count : 60}" min="1">
                </div>
            </div>
            <div class="flex justify-between mt-2">
                <button type="button" class="btn btn-ghost" data-action="close-modal">Cancel</button>
                <button type="submit" class="btn btn-primary">${c ? 'Update' : 'Add'} Class</button>
            </div>
        </form>
    `);
}

async function saveClass(e, id) {
    e.preventDefault();
    const data = {
        name: document.getElementById('c-name').value,
        branch: document.getElementById('c-branch').value,
        semester: parseInt(document.getElementById('c-sem').value),
        student_count: parseInt(document.getElementById('c-students').value),
    };
    try {
        if (id) await API_METHODS.updateClass(id, data);
        else await API_METHODS.createClass(data);
        closeModal();
        showToast(id ? 'Class updated' : 'Class added', 'success');
        await renderDataManagement(document.getElementById('page-container'));
    } catch (err) { showToast(err.message, 'error'); }
}

// ── Faculty-Subject Assignment Modal ──
function openFacultySubjectModal(id) {
    const fs = id ? state.facultySubjects.find(x => x.id === id) : null;
    openModal(fs ? 'Edit Faculty Subject Assignment' : 'Assign Faculty to Subject', `
        <form data-form="faculty-subject" data-id="${id || ''}">
            <div class="form-group">
                <label class="form-label" for="fs-faculty">Faculty *</label>
                <select class="form-select" id="fs-faculty" required>
                    <option value="">Select Faculty...</option>
                    ${state.faculty.map(f => `<option value="${f.id}" ${fs?.faculty_id === f.id ? 'selected' : ''}>${escapeHtml(f.name)} (${escapeHtml(f.code)})</option>`).join('')}
                </select>
            </div>
            <div class="form-group">
                <label class="form-label" for="fs-subject">Subject *</label>
                <select class="form-select" id="fs-subject" required>
                    <option value="">Select Subject...</option>
                    ${state.subjects.map(s => `<option value="${s.id}" ${fs?.subject_id === s.id ? 'selected' : ''}>${escapeHtml(s.name)} (${escapeHtml(s.code)})</option>`).join('')}
                </select>
            </div>
            <div class="form-group">
                <label class="form-label" for="fs-class">Class Section (Optional)</label>
                <select class="form-select" id="fs-class">
                    <option value="">All Classes</option>
                    ${state.classes.map(c => `<option value="${c.id}" ${fs?.class_id === c.id ? 'selected' : ''}>${escapeHtml(c.name)} — ${escapeHtml(c.branch)}</option>`).join('')}
                </select>
            </div>
            <div class="form-group">
                <label class="form-label" for="fs-pref-type">Preferred Slot / Period</label>
                <select class="form-select" id="fs-pref-type">
                    <option value="none">None</option>
                    ${TIME_SLOTS.map((s, idx) => `<option value="${idx}" ${fs?.preferred_period === idx ? 'selected' : ''}>Period ${idx+1} (${escapeHtml(s)})</option>`).join('')}
                </select>
            </div>
            <div class="flex justify-between mt-2">
                <button type="button" class="btn btn-ghost" data-action="close-modal">Cancel</button>
                <button type="submit" class="btn btn-primary">${fs ? 'Update' : 'Assign'}</button>
            </div>
        </form>
    `);
}

function toggleFacultySubjectPrefFields(value) {
    // Left empty since preference dropdown now contains the periods directly
}

async function saveFacultySubject(e, id) {
    e.preventDefault();
    const periodVal = document.getElementById('fs-pref-type').value;
    const classVal = document.getElementById('fs-class').value;

    const data = {
        faculty_id: parseInt(document.getElementById('fs-faculty').value),
        subject_id: parseInt(document.getElementById('fs-subject').value),
        class_id: classVal ? parseInt(classVal) : null,
        preference_type: periodVal === 'none' ? 'none' : 'specific',
        preferred_day: null,
        preferred_period: periodVal === 'none' ? null : parseInt(periodVal)
    };

    try {
        if (id) {
            await API_METHODS.updateFacultySubject(id, data);
            showToast('Assignment updated', 'success');
        } else {
            await API_METHODS.createFacultySubject(data);
            showToast('Faculty-Subject assigned', 'success');
        }
        closeModal();
        await renderDataManagement(document.getElementById('page-container'));
    } catch (err) { showToast(err.message, 'error'); }
}

async function deleteFacultySubject(id) {
    if (!confirm('Remove this assignment?')) return;
    try {
        await API_METHODS.deleteFacultySubject(id);
        showToast('Assignment removed', 'success');
        state.dataTab = 'faculty-subjects';
        await renderDataManagement(document.getElementById('page-container'));
    } catch (err) { showToast(err.message, 'error'); }
}

// ── Class-Subject Assignment Modal ──
function openClassSubjectModal(id) {
    const cs = id ? state.classSubjects.find(x => x.id === id) : null;
    const isCommon = cs ? (state.subjects.find(s => s.id === cs.subject_id)?.is_common || false) : false;
    openModal(cs ? 'Edit Class Subject Assignment' : 'Assign Subject to Class', `
        <form data-form="class-subject" data-id="${id || ''}">
            <div class="form-group">
                <label class="form-label" for="cs-class">Class *</label>
                <select class="form-select" id="cs-class" required>
                    <option value="">Select Class...</option>
                    <option value="ALL" ${isCommon ? 'selected' : ''}>Common to All Sections (ALL CLASSES)</option>
                    ${state.classes.map(c => `<option value="${c.id}" ${!isCommon && cs?.class_id === c.id ? 'selected' : ''}>${escapeHtml(c.name)} — ${escapeHtml(c.branch)}</option>`).join('')}
                </select>
            </div>
            <div class="form-group">
                <label class="form-label" for="cs-subject">Subject *</label>
                <select class="form-select" id="cs-subject" required>
                    <option value="">Select Subject...</option>
                    ${state.subjects.map(s => `<option value="${s.id}" ${cs?.subject_id === s.id ? 'selected' : ''}>${escapeHtml(s.name)} (${escapeHtml(s.code)})</option>`).join('')}
                </select>
            </div>
            <div class="form-group">
                <label class="form-label" for="cs-hours">Hours/Week *</label>
                <input class="form-input" type="number" id="cs-hours" value="${cs ? cs.hours_per_week : 3}" min="1" max="50" required>
            </div>
            <div class="flex justify-between mt-2">
                <button type="button" class="btn btn-ghost" data-action="close-modal">Cancel</button>
                <button type="submit" class="btn btn-primary">${cs ? 'Update' : 'Assign'}</button>
            </div>
        </form>
    `);
}

async function saveClassSubject(e, id) {
    e.preventDefault();
    try {
        const classVal = document.getElementById('cs-class').value;
        const data = {
            class_id: classVal === 'ALL' ? 'ALL CLASSES' : parseInt(classVal),
            subject_id: parseInt(document.getElementById('cs-subject').value),
            hours_per_week: parseInt(document.getElementById('cs-hours').value),
        };
        if (id) {
            await API_METHODS.updateClassSubject(id, data);
            showToast('Assignment updated', 'success');
        } else {
            await API_METHODS.createClassSubject(data);
            showToast('Class-Subject assigned', 'success');
        }
        closeModal();
        state.dataTab = 'class-subjects';
        await renderDataManagement(document.getElementById('page-container'));
    } catch (err) { showToast(err.message, 'error'); }
}

async function deleteClassSubject(id) {
    if (!confirm('Remove this assignment?')) return;
    try {
        await API_METHODS.deleteClassSubject(id);
        showToast('Assignment removed', 'success');
        state.dataTab = 'class-subjects';
        await renderDataManagement(document.getElementById('page-container'));
    } catch (err) { showToast(err.message, 'error'); }
}

// ── Generic Delete ──
async function deleteEntity(type, id) {
    const list = state[type] || [];
    const item = list.find(x => x.id === id);
    const name = item ? item.name : `#${id}`;
    if (!confirm(`Delete "${name}"? This cannot be undone.`)) return;
    try {
        const methods = {
            faculty: API_METHODS.deleteFaculty,
            subjects: API_METHODS.deleteSubject,
            rooms: API_METHODS.deleteRoom,
            classes: API_METHODS.deleteClass,
        };
        await methods[type](id);
        showToast(`${name} deleted`, 'success');
        state.dataTab = type;
        await renderDataManagement(document.getElementById('page-container'));
    } catch (err) { showToast(err.message, 'error'); }
}


/* ═══════════════════════════════════════════════════════════
   GENERATE TIMETABLE PAGE
   ═══════════════════════════════════════════════════════════ */

async function renderGenerate(container) {
    const classes = await API_METHODS.getClasses();
    state.classes = classes;

    container.innerHTML = `
        <div class="page-header">
            <h2>🧠 Generate Timetable</h2>
            <p>AI-powered scheduling using Constraint Satisfaction Problem (CSP) solver</p>
        </div>

        <div class="generate-container">
            <div class="card generate-card">
                <div class="card-body" id="generate-form-area">
                    <div class="form-group">
                        <label class="form-label" for="gen-name">Timetable Name</label>
                        <input class="form-input" id="gen-name" value="6th Semester Timetable — ${new Date().toLocaleDateString()}" placeholder="Enter timetable name">
                    </div>

                    <div class="form-group">
                        <span class="form-label">Select Classes (leave empty for all)</span>
                        <div style="display:flex; flex-direction:column; gap:8px;">
                            ${classes.map(c => `
                                <label class="form-check">
                                    <input type="checkbox" value="${c.id}" class="gen-class-check" checked>
                                    <span>${escapeHtml(c.name)} — ${escapeHtml(c.branch)} (Sem ${c.semester})</span>
                                </label>
                            `).join('')}
                        </div>
                    </div>

                    <div class="form-row">
                        <div class="form-group">
                            <label class="form-label" for="gen-iterations">AI Optimization Iterations</label>
                            <select class="form-select" id="gen-iterations">
                                <option value="1000">1000 (Fast)</option>
                                <option value="2000" selected>2000 (Balanced)</option>
                                <option value="5000">5000 (High Quality)</option>
                                <option value="10000">10000 (Maximum)</option>
                            </select>
                        </div>
                    </div>

                    <div class="card" style="background: rgba(99,102,241,0.06); border-color: rgba(99,102,241,0.15); margin: 16px 0;">
                        <div class="card-body" style="padding:16px;">
                            <h4 style="font-size:0.88rem; margin-bottom:8px;">🔬 AI Algorithm Details</h4>
                            <ul style="font-size:0.82rem; color: var(--text-secondary); list-style: none; padding:0;">
                                <li style="margin-bottom:4px;">✅ <strong>Hard Constraints:</strong> No teacher/room/class overlaps</li>
                                <li style="margin-bottom:4px;">⚡ <strong>Soft Constraints:</strong> Balanced load, minimal gaps, lab preferences</li>
                                <li style="margin-bottom:4px;">🧬 <strong>Method:</strong> Greedy Construction + Hill Climbing Optimization</li>
                                <li>📊 <strong>Output:</strong> Fitness score (0-100%) with conflict analysis</li>
                            </ul>
                        </div>
                    </div>

                    <button type="button" class="btn btn-primary btn-lg w-full" data-action="start-generation" id="generate-btn" style="justify-content: space-between;">
                        <div style="display: flex; align-items: center; gap: 8px;">
                            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"></rect><line x1="16" y1="2" x2="16" y2="6"></line><line x1="8" y1="2" x2="8" y2="6"></line><line x1="3" y1="10" x2="21" y2="10"></line></svg>
                            <span>Generate Optimized Timetable</span>
                        </div>
                        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="5" y1="12" x2="19" y2="12"></line><polyline points="12 5 19 12 12 19"></polyline></svg>
                    </button>
                </div>

                <div class="generate-progress" id="generate-progress">
                    <div class="ai-loader">
                        <div class="ring"></div>
                        <div class="ring"></div>
                        <div class="ring"></div>
                        <div class="core"></div>
                    </div>
                    <h3>AI Engine Processing...</h3>
                    <p id="progress-text">Analyzing constraints and generating optimal schedule</p>
                </div>
            </div>

            <div id="generate-result" class="mt-3"></div>
        </div>
    `;
}

async function startGeneration() {
    const name = document.getElementById('gen-name').value || 'Generated Timetable';
    const checkboxes = document.querySelectorAll('.gen-class-check:checked');
    const classIds = Array.from(checkboxes).map(cb => parseInt(cb.value));
    const iterations = parseInt(document.getElementById('gen-iterations').value);

    // Show progress
    document.getElementById('generate-form-area').style.display = 'none';
    document.getElementById('generate-progress').classList.add('active');

    const progressTexts = [
        'Initializing 3D scheduling matrix...',
        'Loading constraint framework...',
        'Running greedy construction algorithm...',
        'Evaluating hard constraints (C1, C2, C3)...',
        'Optimizing soft constraints via hill climbing...',
        'Calculating fitness score...',
        'Finalizing optimized schedule...',
    ];

    let textIdx = 0;
    const progressInterval = setInterval(() => {
        textIdx = (textIdx + 1) % progressTexts.length;
        const el = document.getElementById('progress-text');
        if (el) el.textContent = progressTexts[textIdx];
    }, 1500);

    try {
        const result = await API_METHODS.generateTimetable({
            name: name,
            class_ids: classIds.length > 0 ? classIds : null,
            max_iterations: iterations,
        });

        clearInterval(progressInterval);
        document.getElementById('generate-progress').classList.remove('active');
        document.getElementById('generate-form-area').style.display = 'block';

        state.currentTimetable = result;

        // Show result
        document.getElementById('generate-result').innerHTML = `
            <div class="card" style="border-color: var(--accent-emerald); border-width: 1px;">
                <div class="card-body">
                    <h3 style="color: var(--accent-emerald); margin-bottom: 16px;">✅ Timetable Generated Successfully!</h3>

                    <div class="score-display">
                        <div class="score-item primary">
                            <div style="display: flex; align-items: center; justify-content: center; gap: 8px;">
                                <div class="score-value" style="margin-bottom: 0;">${result.fitness_score.toFixed(1)}%</div>
                                ${result.fitness_reasons && result.fitness_reasons.length > 0 ? `
                                    <div class="fitness-tooltip-container">
                                        <svg class="info-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="opacity: 0.7; cursor: pointer; color: var(--text-secondary);">
                                            <circle cx="12" cy="12" r="10"></circle>
                                            <line x1="12" y1="16" x2="12" y2="12"></line>
                                            <line x1="12" y1="8" x2="12.01" y2="8"></line>
                                        </svg>
                                        <div class="fitness-tooltip-text">
                                            <strong style="display: block; margin-bottom: 6px; border-bottom: 1px solid var(--border-subtle); padding-bottom: 4px; color: var(--text-primary);">Deductions:</strong>
                                            <ul style="margin: 0; padding-left: 14px; list-style-type: disc;">
                                                ${result.fitness_reasons.map(reason => `<li style="margin-bottom: 4px;">${escapeHtml(reason)}</li>`).join('')}
                                            </ul>
                                        </div>
                                    </div>
                                ` : ''}
                            </div>
                            <div class="score-label">Fitness Score</div>
                        </div>
                        <div class="score-item ${result.hard_violations === 0 ? 'success' : 'warning'}">
                            <div class="score-value" style="display: flex; align-items: center; justify-content: center; gap: 8px;">
                                <span>${result.hard_violations}</span>
                                ${result.hard_violations > 0 && result.violation_details && Object.keys(result.violation_details).length > 0 ? `
                                    <div class="fitness-tooltip-container">
                                        <svg class="info-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="opacity: 0.7; cursor: pointer; color: var(--text-secondary);">
                                            <circle cx="12" cy="12" r="10"></circle>
                                            <line x1="12" y1="16" x2="12" y2="12"></line>
                                            <line x1="12" y1="8" x2="12.01" y2="8"></line>
                                        </svg>
                                        <div class="fitness-tooltip-text">
                                            <strong style="display: block; margin-bottom: 6px; border-bottom: 1px solid var(--border-subtle); padding-bottom: 4px; color: var(--text-primary);">Violations:</strong>
                                            <ul style="margin: 0; padding-left: 14px; list-style-type: disc;">
                                                ${Object.entries(result.violation_details)
                                                    .filter(([_, val]) => val > 0)
                                                    .map(([key, val]) => `<li style="margin-bottom: 4px;">${escapeHtml(key)}: ${val}</li>`)
                                                    .join('')}
                                            </ul>
                                        </div>
                                    </div>
                                ` : ''}
                            </div>
                            <div class="score-label">Hard Violations</div>
                            ${result.hard_violations > 0 && result.violation_details && Object.keys(result.violation_details).length > 0 ? `
                                <div style="font-size: 0.7rem; color: var(--text-secondary); margin-top: 6px; font-weight: 500; max-width: 180px; margin-left: auto; margin-right: auto; line-height: 1.2;">
                                    Reasons: ${Object.entries(result.violation_details)
                                        .filter(([_, val]) => val > 0)
                                        .map(([key]) => escapeHtml(key))
                                        .join(', ')}
                                </div>
                            ` : ''}
                        </div>
                        <div class="score-item info">
                            <div class="score-value">${result.soft_score.toFixed(1)}</div>
                            <div class="score-label">Soft Score</div>
                        </div>
                        <div class="score-item warning">
                            <div class="score-value">${result.generation_time.toFixed(2)}s</div>
                            <div class="score-label">Generation Time</div>
                        </div>
                    </div>

                    <p class="text-sm text-muted mb-2">Total entries: ${result.total_entries} | Conflicts: ${result.conflicts ? result.conflicts.length : 0}</p>

                    <div class="flex gap-2 flex-wrap">
                        <button type="button" class="btn btn-primary" data-action="view-timetable" data-id="${result.id}">📅 View Timetable</button>
                        <button type="button" class="btn btn-secondary" data-nav="conflicts">🔍 Analyze Conflicts</button>
                        <button type="button" class="btn btn-secondary" data-nav="export">📥 Export</button>
                    </div>
                </div>
            </div>
        `;

        showToast(`Timetable generated with ${result.fitness_score.toFixed(1)}% fitness!`, 'success');
    } catch (err) {
        clearInterval(progressInterval);
        document.getElementById('generate-progress').classList.remove('active');
        document.getElementById('generate-form-area').style.display = 'block';
        
        const isConfigError = err.message.toLowerCase().includes('configured') || 
                              err.message.toLowerCase().includes('assignment');
                              
        document.getElementById('generate-result').innerHTML = `
            <div class="card" style="border-color: var(--accent-red); margin-top: 16px;">
                <div class="card-body">
                    <h3 style="color: var(--accent-red); margin-bottom: 8px;">❌ Generation Failed</h3>
                    <p class="text-muted mt-1" style="font-size: 1.05rem; font-weight: 500;">${escapeHtml(err.message)}</p>
                    ${isConfigError ? '' : `
                        <p class="text-sm text-muted mt-2" style="background: rgba(239, 68, 68, 0.05); padding: 12px; border-radius: 6px; border-left: 3px solid var(--accent-red); margin-top: 12px;">
                            💡 <strong>Troubleshooting:</strong> Make sure you have faculty-subject and class-subject assignments configured.
                        </p>
                    `}
                </div>
            </div>
        `;
        showToast('Generation failed: ' + err.message, 'error');
    }
}


/* ═══════════════════════════════════════════════════════════
   VIEW TIMETABLE PAGE
   ═══════════════════════════════════════════════════════════ */

async function renderTimetable(container) {
    const timetables = await API_METHODS.getTimetables();
    state.timetables = timetables;

    if (!state.currentTimetable && timetables.length > 0) {
        state.currentTimetable = await API_METHODS.getTimetable(timetables[0].id);
    }

    container.innerHTML = `
        <div class="page-header page-header-flex">
            <div>
                <h2>📅 View Timetable</h2>
                <p>Interactive schedule grid with conflict highlighting</p>
            </div>
            <div class="flex gap-2">
                <button type="button" class="btn btn-secondary" data-action="print-page">🖨️ Print</button>
            </div>
        </div>

        ${timetables.length === 0 ? `
            <div class="card">
                <div class="card-body empty-state">
                    <p style="font-size:1.1rem;">No timetables generated yet</p>
                    <p class="text-muted">Generate your first timetable to see it here</p>
                    <button type="button" class="btn btn-primary mt-2" data-nav="generate">🧠 Generate Now</button>
                </div>
            </div>
        ` : `
            <div class="timetable-controls">
                <div class="form-group" style="margin-bottom:0; min-width:250px;">
                    <label class="sr-only" for="tt-selector">Select Timetable</label>
                    <select class="form-select" id="tt-selector" aria-label="Select Timetable">
                        ${timetables.map(tt => `
                            <option value="${tt.id}" ${state.currentTimetable?.id === tt.id ? 'selected' : ''}>
                                ${escapeHtml(tt.name)} (${tt.fitness_score.toFixed(1)}%)
                            </option>
                        `).join('')}
                    </select>
                </div>
                <div class="form-group" style="margin-bottom:0; min-width:180px;">
                    <label class="sr-only" for="tt-class-filter">Filter by Class</label>
                    <select class="form-select" id="tt-class-filter" aria-label="Filter by Class">
                        <option value="all">All Classes</option>
                        ${getUniqueClasses().map(c => `
                            <option value="${c.id}">${escapeHtml(c.name)}</option>
                        `).join('')}
                    </select>
                </div>
                <button type="button" class="btn btn-danger btn-sm" data-action="delete-timetable-view">🗑️ Delete</button>
                <button type="button" class="btn btn-secondary btn-sm" data-action="open-delete-all-modal">🗑️ Delete All History</button>
            </div>

            <div id="timetable-grid-area"></div>
        `}
    `;

    if (state.currentTimetable) {
        renderTimetableGrid('all');
    }
}

function getUniqueClasses() {
    if (!state.currentTimetable?.entries) return [];
    const seen = new Map();
    state.currentTimetable.entries.forEach(e => {
        if (!seen.has(e.class_id)) {
            seen.set(e.class_id, { id: e.class_id, name: e.class_name });
        }
    });
    return Array.from(seen.values());
}

async function onTimetableSelect(id) {
    state.currentTimetable = await API_METHODS.getTimetable(parseInt(id));
    // Re-render class filter options
    const filter = document.getElementById('tt-class-filter');
    if (filter) {
        const classes = getUniqueClasses();
        filter.innerHTML = `<option value="all">All Classes</option>` +
            classes.map(c => `<option value="${c.id}">${escapeHtml(c.name)}</option>`).join('');
    }
    renderTimetableGrid('all');
}

function onClassFilter(val) {
    renderTimetableGrid(val);
}

function renderTimetableGrid(classFilter) {
    const area = document.getElementById('timetable-grid-area');
    if (!area || !state.currentTimetable) return;

    let entries = state.currentTimetable.entries || [];
    if (classFilter !== 'all') {
        entries = entries.filter(e => e.class_id === parseInt(classFilter));
    }

    // Group entries by class for separate grids
    const classesSeen = new Map();
    entries.forEach(e => {
        if (!classesSeen.has(e.class_id)) {
            classesSeen.set(e.class_id, { name: e.class_name, entries: [] });
        }
        classesSeen.get(e.class_id).entries.push(e);
    });

    let html = '';

    // Score bar
    html += `
        <div class="score-display mb-2">
            <div class="score-item primary">
                <div style="display: flex; align-items: center; justify-content: center; gap: 8px;">
                    <div class="score-value" style="margin-bottom: 0;">${state.currentTimetable.fitness_score.toFixed(1)}%</div>
                    ${state.currentTimetable.fitness_reasons && state.currentTimetable.fitness_reasons.length > 0 ? `
                        <div class="fitness-tooltip-container" role="button" tabindex="0" aria-label="View fitness score deductions">
                            <svg class="info-icon" aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="opacity: 0.7; cursor: pointer; color: var(--text-secondary);">
                                <circle cx="12" cy="12" r="10"></circle>
                                <line x1="12" y1="16" x2="12" y2="12"></line>
                                <line x1="12" y1="8" x2="12.01" y2="8"></line>
                            </svg>
                            <div class="fitness-tooltip-text">
                                <strong style="display: block; margin-bottom: 6px; border-bottom: 1px solid var(--border-subtle); padding-bottom: 4px; color: var(--text-primary);">Deductions:</strong>
                                <ul style="margin: 0; padding-left: 14px; list-style-type: disc;">
                                    ${state.currentTimetable.fitness_reasons.map(reason => `<li style="margin-bottom: 4px;">${escapeHtml(reason)}</li>`).join('')}
                                </ul>
                            </div>
                        </div>
                    ` : ''}
                </div>
                <div class="score-label">Fitness</div>
            </div>
            <div class="score-item ${state.currentTimetable.hard_violations === 0 ? 'success' : 'warning'}">
                <div class="score-value" style="display: flex; align-items: center; justify-content: center; gap: 8px;">
                    <span>${state.currentTimetable.hard_violations}</span>
                    ${state.currentTimetable.hard_violations > 0 && state.currentTimetable.violation_details && Object.keys(state.currentTimetable.violation_details).length > 0 ? `
                        <div class="fitness-tooltip-container" role="button" tabindex="0" aria-label="View hard constraint violations">
                            <svg class="info-icon" aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="opacity: 0.7; cursor: pointer; color: var(--text-secondary);">
                                <circle cx="12" cy="12" r="10"></circle>
                                <line x1="12" y1="16" x2="12" y2="12"></line>
                                <line x1="12" y1="8" x2="12.01" y2="8"></line>
                            </svg>
                            <div class="fitness-tooltip-text">
                                <strong style="display: block; margin-bottom: 6px; border-bottom: 1px solid var(--border-subtle); padding-bottom: 4px; color: var(--text-primary);">Violations:</strong>
                                <ul style="margin: 0; padding-left: 14px; list-style-type: disc;">
                                    ${Object.entries(state.currentTimetable.violation_details)
                                        .filter(([_, val]) => val > 0)
                                        .map(([key, val]) => `<li style="margin-bottom: 4px;">${escapeHtml(key)}: ${val}</li>`)
                                        .join('')}
                                </ul>
                            </div>
                        </div>
                    ` : ''}
                </div>
                <div class="score-label">Violations</div>
                ${state.currentTimetable.hard_violations > 0 && state.currentTimetable.violation_details && Object.keys(state.currentTimetable.violation_details).length > 0 ? `
                    <div style="font-size: 0.7rem; color: var(--text-secondary); margin-top: 6px; font-weight: 500; max-width: 180px; margin-left: auto; margin-right: auto; line-height: 1.2;">
                        Reasons: ${Object.entries(state.currentTimetable.violation_details)
                            .filter(([_, val]) => val > 0)
                            .map(([key]) => escapeHtml(key))
                            .join(', ')}
                    </div>
                ` : ''}
            </div>
            <div class="score-item info">
                <div class="score-value">${state.currentTimetable.generation_time.toFixed(2)}s</div>
                <div class="score-label">Gen. Time</div>
            </div>
        </div>
    `;

    classesSeen.forEach((data, classId) => {
        html += `<div class="card mb-2 timetable-class-card">
            <div class="card-header">
                <h3>📋 ${escapeHtml(data.name)}</h3>
                <span class="badge badge-theory">${data.entries.length} entries</span>
            </div>
            <div class="card-body" style="padding:12px;">
                ${buildGridHTML(data.entries, state.currentTimetable?.days, state.currentTimetable?.time_slots, state.currentTimetable, data.name)}
            </div>
        </div>`;
    });

    if (classesSeen.size === 0) {
        html = '<div class="card"><div class="card-body empty-state"><p>No entries for this filter</p></div></div>';
    }

    area.innerHTML = html;
}

function buildGridHTML(entries, gridDays, gridTimeSlots, timetableInfo, className = '') {
    const days = gridDays && gridDays.length > 0 ? gridDays : DAYS;
    const timeSlots = gridTimeSlots && gridTimeSlots.length > 0 ? gridTimeSlots : TIME_SLOTS;

    // Get the break details from the specific timetable or fallback to active settings
    const shortBreakAfter = timetableInfo?.short_break_after !== undefined ? timetableInfo.short_break_after : (state.settings?.short_break_after || 0);
    const shortBreak2After = timetableInfo?.short_break_2_after !== undefined ? timetableInfo.short_break_2_after : (state.settings?.short_break_2_after || 0);
    const lunchAfter = timetableInfo?.lunch_after !== undefined ? timetableInfo.lunch_after : (state.settings?.lunch_after || 0);


    // Build a 2D map: [slot][day] -> entry
    const grid = {};
    entries.forEach(e => {
        const key = `${e.time_slot}-${e.day}`;
        if (!grid[key]) grid[key] = [];
        grid[key].push(e);
    });

    const captionText = className ? `Weekly timetable for ${escapeHtml(className)}` : 'Weekly class timetable';
    let html = `<div class="timetable-grid-wrapper"><table class="timetable-grid"><caption class="sr-only">${captionText}</caption>`;

    // Header row
    html += `<thead><tr><th scope="col" class="time-header">Time / Day</th>`;
    days.forEach(d => { html += `<th scope="col" class="day-header">${escapeHtml(d)}</th>`; });
    html += `</tr></thead><tbody>`;

    // Rows
    for (let slot = 0; slot < timeSlots.length; slot++) {
        // Dynamic gap-detection for lunch/short breaks
        if (slot > 0) {
            const prevSlotNum = slot; // 1-based period number of the previous slot
            const prevSlot = timeSlots[slot - 1];
            const currSlot = timeSlots[slot];
            const prevParts = prevSlot.split('-').map(p => p.trim());
            const currParts = currSlot.split('-').map(p => p.trim());
            if (prevParts.length === 2 && currParts.length === 2) {
                const prevEnd = prevParts[1];
                const currStart = currParts[0];
                
                let isBreak = false;
                let breakLabel = "";
                
                if (prevSlotNum === lunchAfter) {
                    isBreak = true;
                    breakLabel = "🍽️ Lunch Break";
                } else if (prevSlotNum === shortBreakAfter) {
                    isBreak = true;
                    breakLabel = "☕ Short Break";
                } else if (prevSlotNum === shortBreak2After) {
                    isBreak = true;
                    breakLabel = "☕ Short Break 2";
                }

                
                if (isBreak) {
                    html += `<tr class="break-row"><th scope="row" class="time-cell" style="color:var(--accent-amber);">${escapeHtml(prevEnd)} - ${escapeHtml(currStart)}</th>`;
                    for (let d = 0; d < days.length; d++) {
                        html += `<td class="break-cell">${breakLabel}</td>`;
                    }
                    html += `</tr>`;
                }
            }
        }

        html += `<tr><th scope="row" class="time-cell">${escapeHtml(timeSlots[slot])}</th>`;
        for (let day = 0; day < days.length; day++) {
            const key = `${slot}-${day}`;
            const cellEntries = grid[key] || [];

            if (cellEntries.length === 0) {
                html += `<td></td>`;
            } else if (cellEntries.length === 1) {
                const e = cellEntries[0];
                const bgColor = e.subject_color || '#667eea';
                html += `<td>
                    <div class="tt-cell" style="background:${hexToRgba(bgColor, 0.2)}; border-left-color:${bgColor};">
                        <span class="tt-subject"style="color:${bgColor};">${escapeHtml(e.subject_name)}</span>
                        <span class="tt-faculty" style="color:var(--text-primary);">${escapeHtml(e.faculty_code || e.faculty_name)}</span>
                        <span class="tt-room" style="color:var(--text-secondary);">📍 ${escapeHtml(e.room_name)}</span>
                    </div>
                </td>`;
            } else {
                // Conflict! Multiple entries in same slot
                html += `<td>`;
                cellEntries.forEach(e => {
                    const bgColor = e.subject_color || '#667eea';
                    html += `<div class="tt-cell conflict" style="background:${hexToRgba(bgColor, 0.15)}; border-left-color:${bgColor}; margin-bottom:4px;">
                        <span class="tt-subject" style="color:${bgColor};">${escapeHtml(e.subject_name)}</span>
                        <span class="tt-faculty" style="color:var(--text-primary);">${escapeHtml(e.faculty_code || e.faculty_name)} ⚠️</span>
                        <span class="tt-room" style="color:var(--text-secondary);">📍 ${escapeHtml(e.room_name)}</span>
                    </div>`;
                });
                html += `</td>`;
            }
        }
        html += `</tr>`;
    }

    html += `</tbody></table></div>`;
    return html;
}

async function deleteTimetableFromView() {
    if (!state.currentTimetable) return;
    if (!confirm(`Delete "${state.currentTimetable.name}"?`)) return;
    try {
        await API_METHODS.deleteTimetable(state.currentTimetable.id);
        state.currentTimetable = null;
        showToast('Timetable deleted', 'success');
        navigateTo('timetable');
    } catch (err) { showToast(err.message, 'error'); }
}

function openDeleteAllConfirmationModal() {
    openModal("Delete All Saved Timetables", `
        <div style="margin-bottom:20px;">
            <p>Are you sure you want to delete all saved timetables? This action cannot be undone.</p>
        </div>
        <div class="flex justify-end gap-2">
            <button type="button" class="btn btn-secondary" data-action="close-modal">Cancel</button>
            <button type="button" class="btn btn-danger" data-action="confirm-delete-all">Confirm</button>
        </div>
    `);
}

async function confirmDeleteAllTimetables() {
    document.getElementById('modal-overlay').classList.add('hidden');
    try {
        await API_METHODS.deleteAllTimetables();
        state.timetables = [];
        state.currentTimetable = null;
        showToast('All saved timetables deleted successfully', 'success');
        navigateTo('timetable');
    } catch (err) {
        showToast(err.message, 'error');
    }
}


/* ═══════════════════════════════════════════════════════════
   CONFLICT ANALYSIS PAGE
   ═══════════════════════════════════════════════════════════ */

async function renderConflicts(container) {
    const timetables = await API_METHODS.getTimetables();
    state.timetables = timetables;

    container.innerHTML = `
        <div class="page-header">
            <h2>⚠️ Conflict Analysis</h2>
            <p>Detect and analyze scheduling conflicts in generated timetables</p>
        </div>

        ${timetables.length === 0 ? `
            <div class="card"><div class="card-body empty-state">
                <p>No timetables to analyze</p>
                <button type="button" class="btn btn-primary mt-2" data-nav="generate">Generate First</button>
            </div></div>
        ` : `
            <div class="form-group" style="max-width:400px; margin-bottom:20px;">
                <label class="form-label" for="conflict-tt-select">Select Timetable</label>
                <select class="form-select" id="conflict-tt-select">
                    <option value="">Choose a timetable...</option>
                    ${timetables.map(tt => `
                        <option value="${tt.id}" ${state.currentTimetable?.id === tt.id ? 'selected' : ''}>
                            ${escapeHtml(tt.name)} (${tt.fitness_score.toFixed(1)}%)
                        </option>
                    `).join('')}
                </select>
            </div>
            <div id="conflict-results"></div>
        `}
    `;

    if (state.currentTimetable) {
        analyzeConflicts(state.currentTimetable.id);
    }
}

async function analyzeConflicts(id) {
    if (!id) return;
    const results = document.getElementById('conflict-results');
    results.innerHTML = '<div class="page-loader" style="min-height:200px;"><div class="loader-spinner"></div></div>';

    try {
        const data = await API_METHODS.getConflicts(parseInt(id));
        const conflicts = data.conflicts || [];

        if (conflicts.length === 0) {
            results.innerHTML = `
                <div class="card">
                    <div class="card-body" style="text-align:center; padding:48px;">
                        <div style="font-size:3rem; margin-bottom:16px;">✅</div>
                        <h3 style="color: var(--accent-emerald); margin-bottom:8px;">No Conflicts Detected!</h3>
                        <p class="text-muted">This timetable has zero hard constraint violations. All faculty, room, and class assignments are conflict-free.</p>
                    </div>
                </div>
            `;
        } else {
            results.innerHTML = `
                <div class="card mb-2" style="border-left: 3px solid var(--accent-red);">
                    <div class="card-body">
                        <h3 style="color: var(--accent-red);">${conflicts.length} Conflict${conflicts.length > 1 ? 's' : ''} Found</h3>
                        <p class="text-muted text-sm">These need to be resolved for an optimal timetable.</p>
                    </div>
                </div>
                ${conflicts.map((c, i) => `
                    <div class="conflict-item severity-${c.severity}">
                        <div class="conflict-icon">⚠️</div>
                        <div class="conflict-details">
                            <h4>${escapeHtml(c.type)}</h4>
                            <p>${escapeHtml(c.description)}</p>
                        </div>
                    </div>
                `).join('')}
            `;
        }
    } catch (err) {
        results.innerHTML = `<div class="card"><div class="card-body text-muted">Error: ${escapeHtml(err.message)}</div></div>`;
    }
}


/* ═══════════════════════════════════════════════════════════
   EXPORT PAGE
   ═══════════════════════════════════════════════════════════ */

async function renderExport(container) {
    const timetables = await API_METHODS.getTimetables();

    container.innerHTML = `
        <div class="page-header">
            <h2>📥 Export & Download</h2>
            <p>Download generated timetables in various formats</p>
        </div>

        ${timetables.length === 0 ? `
            <div class="card"><div class="card-body empty-state">
                <p>No timetables to export</p>
                <button type="button" class="btn btn-primary mt-2" data-nav="generate">Generate First</button>
            </div></div>
        ` : `
            <div class="form-group" style="max-width:400px; margin-bottom:24px;">
                <label class="form-label" for="export-tt-select">Select Timetable</label>
                <select class="form-select" id="export-tt-select">
                    ${timetables.map(tt => `
                        <option value="${tt.id}" ${state.currentTimetable?.id === tt.id ? 'selected' : ''}>
                            ${escapeHtml(tt.name)} (${tt.fitness_score.toFixed(1)}%)
                        </option>
                    `).join('')}
                </select>
            </div>

            <div class="export-grid">
                <div class="export-option card" role="button" tabindex="0" aria-label="Download timetable as CSV" data-action="export-csv">
                    <div class="export-icon" aria-hidden="true">📄</div>
                    <h4>CSV Download</h4>
                    <p>Spreadsheet-compatible format for Excel/Sheets</p>
                </div>
                <div class="export-option card" role="button" tabindex="0" aria-label="Print timetable" data-action="export-print">
                    <div class="export-icon" aria-hidden="true">🖨️</div>
                    <h4>Print Timetable</h4>
                    <p>Print-friendly layout optimized for paper</p>
                </div>
                <div class="export-option card" role="button" tabindex="0" aria-label="Download timetable as JSON" data-action="export-json">
                    <div class="export-icon" aria-hidden="true">🔧</div>
                    <h4>JSON Data</h4>
                    <p>Raw JSON data for integration with other systems</p>
                </div>
            </div>
        `}
    `;
}

function exportCSV() {
    const ttId = document.getElementById('export-tt-select')?.value;
    if (!ttId) return showToast('Select a timetable first', 'warning');
    window.open(`${API}/timetables/${ttId}/export/csv`, '_blank');
    showToast('CSV download started', 'success');
}

function exportPrint() {
    const ttId = document.getElementById('export-tt-select')?.value;
    if (!ttId) return showToast('Select a timetable first', 'warning');
    viewTimetableById(parseInt(ttId)).then(() => {
        setTimeout(() => window.print(), 500);
    });
}

async function exportJSON() {
    const ttId = document.getElementById('export-tt-select')?.value;
    if (!ttId) return showToast('Select a timetable first', 'warning');
    try {
        const data = await API_METHODS.getTimetable(parseInt(ttId));
        const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `timetable_${ttId}.json`;
        a.click();
        URL.revokeObjectURL(url);
        showToast('JSON download started', 'success');
    } catch (err) {
        showToast('Export failed: ' + err.message, 'error');
    }
}


/* ═══════════════════════════════════════════════════════════
   UTILITY FUNCTIONS
   ═══════════════════════════════════════════════════════════ */

function escapeHtml(text) {
    if (text === null || text === undefined) return '';
    return String(text)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function hexToRgba(hex, alpha) {
    if (!hex) return `rgba(102, 126, 234, ${alpha})`;
    hex = hex.replace('#', '');
    if (hex.length === 3) hex = hex.split('').map(c => c + c).join('');
    const r = parseInt(hex.substring(0, 2), 16);
    const g = parseInt(hex.substring(2, 4), 16);
    const b = parseInt(hex.substring(4, 6), 16);
    return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

function showToast(message, type = 'info') {
    const container = document.getElementById('toast-container');
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    const icons = { success: '✅', error: '❌', info: 'ℹ️', warning: '⚠️' };
    toast.innerHTML = `<span>${icons[type] || ''}</span><span>${escapeHtml(message)}</span>`;
    container.appendChild(toast);
    setTimeout(() => {
        toast.classList.add('removing');
        setTimeout(() => toast.remove(), 300);
    }, 4000);
}

// ── Time Parsing & Formatting Utility Functions ──
function timeToMinutes(timeStr) {
    if (!timeStr) return 0;
    let t = timeStr.trim().toLowerCase();
    const isPM = t.includes('pm');
    const isAM = t.includes('am');
    t = t.replace('am', '').replace('pm', '').trim();
    const parts = t.split(':').map(Number);
    if (parts.length !== 2 || isNaN(parts[0]) || isNaN(parts[1])) return 0;
    let h = parts[0];
    let m = parts[1];
    if (isPM && h < 12) h += 12;
    if (isAM && h === 12) h = 0;
    
    // Standard office hours assumption: 1 to 7 are PM
    if (!isPM && !isAM) {
        if (h >= 1 && h <= 7) h += 12;
    }
    return h * 60 + m;
}

function getMinutesBetween(time1, time2) {
    const m1 = timeToMinutes(time1);
    const m2 = timeToMinutes(time2);
    let diff = m2 - m1;
    if (diff < 0) diff += 24 * 60;
    return diff;
}

function formatMinutesToTime(totalMinutes) {
    totalMinutes = totalMinutes % (24 * 60);
    let h = Math.floor(totalMinutes / 60);
    let m = totalMinutes % 60;
    let displayHour = h % 12;
    if (displayHour === 0) displayHour = 12;
    const hourStr = displayHour.toString().padStart(2, '0');
    const minStr = m.toString().padStart(2, '0');
    return `${hourStr}:${minStr}`;
}

function runAutoGenerateSlots() {
    const startTimeVal = document.getElementById('gen-start-time').value;
    const duration = parseInt(document.getElementById('gen-duration').value) || 60;
    const count = parseInt(document.getElementById('gen-count').value) || 7;
    const shortBreakAfter = parseInt(document.getElementById('gen-short-break-after').value) || 0;
    const shortBreakDuration = parseInt(document.getElementById('gen-short-break-duration').value) || 0;
    const shortBreak2After = parseInt(document.getElementById('gen-short-break-2-after').value) || 0;
    const shortBreak2Duration = parseInt(document.getElementById('gen-short-break-2-duration').value) || 0;
    const lunchAfter = parseInt(document.getElementById('gen-lunch-after').value) || 0;
    const lunchDuration = parseInt(document.getElementById('gen-lunch-duration').value) || 0;
    const periodBreakDuration = parseInt(document.getElementById('gen-period-break').value) || 0;

    
    if (!startTimeVal) {
        showToast('Please specify a start time', 'warning');
        return;
    }
    
    let [hours, minutes] = startTimeVal.split(':').map(Number);
    let currentMin = hours * 60 + minutes;
    
    const slots = [];
    for (let i = 0; i < count; i++) {
        const startStr = formatMinutesToTime(currentMin);
        currentMin += duration;
        const endStr = formatMinutesToTime(currentMin);
        
        slots.push(`${startStr} - ${endStr}`);
        
        // Add break or lunch break after the period (except the last period)
        if (i < count - 1) {
            const periodNum = i + 1;
            if (periodNum === lunchAfter) {
                currentMin += lunchDuration;
            } else if (periodNum === shortBreakAfter) {
                currentMin += shortBreakDuration;
            } else if (periodNum === shortBreak2After) {
                currentMin += shortBreak2Duration;
            } else {
                currentMin += periodBreakDuration;
            }
        }
    }
    
    const container = document.getElementById('settings-slots-container');
    if (!container) return;
    
    container.innerHTML = slots.map((slot, index) => `
        <div class="slot-item" style="display:flex; gap:10px; align-items:center;">
            <span style="min-width:30px; font-weight:600; color:var(--text-secondary);">#${index + 1}</span>
            <input class="form-input" type="text" name="settings-time-slot" aria-label="Time slot #${index + 1}" value="${escapeHtml(slot)}" placeholder="e.g. 09:00 - 10:00" required>
            <button type="button" class="btn btn-ghost btn-sm" aria-label="Remove time slot #${index + 1}" title="Remove time slot" data-action="remove-time-slot" style="color:var(--accent-red); padding:4px 8px;">🗑️</button>
        </div>
    `).join('');
    
    showToast(`Generated ${count} slots! Click 'Save Settings' at the bottom to apply.`, 'success');
}


/* ═══════════════════════════════════════════════════════════
   SETTINGS & TIMINGS RENDERER
   ═══════════════════════════════════════════════════════════ */

async function renderSettingsTab(el) {
    el.innerHTML = '<div class="page-loader"><div class="loader-spinner"></div><p>Loading settings...</p></div>';
    try {
        const settings = await API_METHODS.getSettings();
        const allDays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
        
        el.innerHTML = `
            <div class="card">
                <div class="card-header">
                    <h3>⚙️ Timings & Days Settings</h3>
                </div>
                <div class="card-body">
                    <form id="settings-form" data-form="settings">
                        <div class="form-group">
                            <label class="form-label">Active Weekdays</label>
                            <div class="flex gap-4 flex-wrap mt-2 mb-4" style="display:flex; flex-wrap:wrap; gap:16px; margin: 12px 0 20px 0;">
                                ${allDays.map(day => `
                                    <label class="form-check" style="display:flex; align-items:center; gap:8px; cursor:pointer;">
                                        <input type="checkbox" name="settings-days" value="${day}" ${settings.days.includes(day) ? 'checked' : ''} style="width:18px; height:18px;">
                                        <span>${day}</span>
                                    </label>
                                `).join('')}
                            </div>
                        </div>
                        
                        <!-- ⚡ Period Slots Auto-Generator -->
                        <div class="card mt-3 mb-4" style="background: rgba(99,102,241,0.03); border-color: rgba(99,102,241,0.15); margin-bottom: 24px;">
                            <div class="card-body" style="padding: 16px;">
                                <h4 style="font-size: 0.95rem; margin-bottom: 12px; display: flex; align-items: center; gap: 8px;">
                                    <span>⚡ Period Slots Auto-Generator</span>
                                </h4>
                                <div style="margin-bottom: 18px;">
                                    <h5 style="font-size: 0.85rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; color: var(--text-secondary); margin-bottom: 10px;">📅 General Period Settings</h5>
                                    <div class="form-row" style="grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 12px; margin-bottom: 12px;">
                                        <div class="form-group" style="margin-bottom:0;">
                                            <label class="form-label" for="gen-start-time" style="font-size:0.75rem; color:var(--text-secondary);">Start Time</label>
                                            <input class="form-input" type="time" id="gen-start-time" value="${escapeHtml(settings.start_time || '09:00')}" style="padding: 8px 12px;">
                                        </div>
                                        <div class="form-group" style="margin-bottom:0;">
                                            <label class="form-label" for="gen-duration" style="font-size:0.75rem; color:var(--text-secondary);">Duration (mins)</label>
                                            <input class="form-input" type="number" id="gen-duration" value="${settings.duration || 60}" min="10" max="180" style="padding: 8px 12px;">
                                        </div>
                                        <div class="form-group" style="margin-bottom:0;">
                                            <label class="form-label" for="gen-count" style="font-size:0.75rem; color:var(--text-secondary);">No. of Periods</label>
                                            <input class="form-input" type="number" id="gen-count" value="${settings.count || 7}" min="1" max="15" style="padding: 8px 12px;">
                                        </div>
                                        <div class="form-group" style="margin-bottom:0;">
                                            <label class="form-label" for="gen-period-break" style="font-size:0.75rem; color:var(--text-secondary);">Break between Periods (mins)</label>
                                            <input class="form-input" type="number" id="gen-period-break" value="${settings.period_break !== undefined ? settings.period_break : 5}" min="0" max="30" style="padding: 8px 12px;">
                                        </div>
                                    </div>
                                </div>
                                
                                <!-- Subsection: Short Break Section -->
                                <div style="margin-bottom: 18px; padding-top: 12px; border-top: 1px dashed var(--border-subtle);">
                                    <h5 style="font-size: 0.85rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; color: var(--text-secondary); margin-bottom: 10px;">☕ Short Break Section</h5>
                                    <div class="form-row" style="grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 12px;">
                                        <div class="form-group" style="margin-bottom:0;">
                                            <label class="form-label" for="gen-short-break-after" style="font-size:0.75rem; color:var(--text-secondary);">Short Break After Period</label>
                                            <input class="form-input" type="number" id="gen-short-break-after" value="${settings.short_break_after !== undefined ? settings.short_break_after : 2}" min="0" max="10" style="padding: 8px 12px;">
                                        </div>
                                        <div class="form-group" style="margin-bottom:0;">
                                            <label class="form-label" for="gen-short-break-duration" style="font-size:0.75rem; color:var(--text-secondary);">Short Break Duration (mins)</label>
                                            <input class="form-input" type="number" id="gen-short-break-duration" value="${settings.short_break_duration !== undefined ? settings.short_break_duration : 15}" min="0" max="60" style="padding: 8px 12px;">
                                        </div>
                                    </div>
                                </div>
                                
                                <!-- Subsection: Short Break 2 Section -->
                                <div style="margin-bottom: 18px; padding-top: 12px; border-top: 1px dashed var(--border-subtle);">
                                    <h5 style="font-size: 0.85rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; color: var(--text-secondary); margin-bottom: 10px;">☕ Short Break 2 Section</h5>
                                    <div class="form-row" style="grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 12px;">
                                        <div class="form-group" style="margin-bottom:0;">
                                            <label class="form-label" for="gen-short-break-2-after" style="font-size:0.75rem; color:var(--text-secondary);">Short Break 2 After Period</label>
                                            <input class="form-input" type="number" id="gen-short-break-2-after" value="${settings.short_break_2_after !== undefined ? settings.short_break_2_after : 0}" min="0" max="10" style="padding: 8px 12px;">
                                        </div>
                                        <div class="form-group" style="margin-bottom:0;">
                                            <label class="form-label" for="gen-short-break-2-duration" style="font-size:0.75rem; color:var(--text-secondary);">Short Break 2 Duration (mins)</label>
                                            <input class="form-input" type="number" id="gen-short-break-2-duration" value="${settings.short_break_2_duration !== undefined ? settings.short_break_2_duration : 0}" min="0" max="60" style="padding: 8px 12px;">
                                        </div>
                                    </div>
                                </div>
                                
                                <!-- Subsection: Lunch Break Section -->
                                <div style="margin-bottom: 20px; padding-top: 12px; border-top: 1px dashed var(--border-subtle);">
                                    <h5 style="font-size: 0.85rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; color: var(--text-secondary); margin-bottom: 10px;">🍽️ Lunch Break Section</h5>
                                    <div class="form-row" style="grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 12px; margin-bottom: 16px;">
                                        <div class="form-group" style="margin-bottom:0;">
                                            <label class="form-label" for="gen-lunch-after" style="font-size:0.75rem; color:var(--text-secondary);">Lunch After Period</label>
                                            <input class="form-input" type="number" id="gen-lunch-after" value="${settings.lunch_after !== undefined ? settings.lunch_after : 4}" min="0" max="10" style="padding: 8px 12px;">
                                        </div>
                                        <div class="form-group" style="margin-bottom:0;">
                                            <label class="form-label" for="gen-lunch-duration" style="font-size:0.75rem; color:var(--text-secondary);">Lunch Duration (mins)</label>
                                            <input class="form-input" type="number" id="gen-lunch-duration" value="${settings.lunch_duration !== undefined ? settings.lunch_duration : 45}" min="0" max="120" style="padding: 8px 12px;">
                                        </div>
                                    </div>
                                </div>
                                
                                <button type="button" class="btn btn-secondary btn-sm" data-action="auto-gen-slots" style="width: 100%; padding: 10px; font-weight: 600;">
                                    ⚡ Generate & Replace Time Slots
                                </button>
                            </div>
                        </div>
                        
                        <div class="form-group mt-3" style="margin-top:24px;">
                            <label class="form-label">Time Slots / Period Timings</label>
                            <p class="text-sm text-muted mb-2" style="font-size:0.85rem; color:var(--text-secondary); margin-bottom:12px;">Define the timing for each class period in order (e.g. 10:00 - 11:00).</p>
                            
                            <div id="settings-slots-container" style="display:flex; flex-direction:column; gap:12px; max-width: 500px;">
                                ${settings.time_slots.map((slot, index) => `
                                    <div class="slot-item" style="display:flex; gap:10px; align-items:center;">
                                        <span style="min-width:30px; font-weight:600; color:var(--text-secondary);">#${index + 1}</span>
                                        <input class="form-input" type="text" name="settings-time-slot" aria-label="Time slot #${index + 1}" value="${escapeHtml(slot)}" placeholder="e.g. 09:00 - 10:00" required>
                                        <button type="button" class="btn btn-ghost btn-sm" aria-label="Remove time slot #${index + 1}" title="Remove time slot" data-action="remove-time-slot" style="color:var(--accent-red); padding:4px 8px;">🗑️</button>
                                    </div>
                                `).join('')}
                            </div>
                            
                            <button type="button" class="btn btn-secondary btn-sm" data-action="add-time-slot" style="margin-top:16px; padding:6px 12px; font-size:0.8rem;">+ Add Time Slot</button>
                        </div>
                        
                        <div style="margin-top:32px; border-top: 1px solid var(--border-subtle); padding-top:20px; display:flex; justify-content:flex-end;">
                            <button type="submit" class="btn btn-primary" style="padding:10px 24px;">💾 Save Settings</button>
                        </div>
                    </form>
                </div>
            </div>
        `;
    } catch (err) {
        el.innerHTML = `<div class="empty-state"><p>Error loading settings: ${escapeHtml(err.message)}</p></div>`;
    }
}

function addTimeSlotRow() {
    const container = document.getElementById('settings-slots-container');
    if (!container) return;
    const count = container.children.length;
    const newRow = document.createElement('div');
    newRow.className = 'slot-item';
    newRow.style = 'display:flex; gap:10px; align-items:center;';
    newRow.innerHTML = `
        <span style="min-width:30px; font-weight:600; color:var(--text-secondary);">#${count + 1}</span>
        <input class="form-input" type="text" name="settings-time-slot" aria-label="Time slot #${count + 1}" value="" placeholder="e.g. 09:00 - 10:00" required>
        <button type="button" class="btn btn-ghost btn-sm" aria-label="Remove time slot #${count + 1}" title="Remove time slot" data-action="remove-time-slot" style="color:var(--accent-red); padding:4px 8px;">🗑️</button>
    `;
    container.appendChild(newRow);
}

function removeTimeSlotRow(btn) {
    const row = btn.closest('.slot-item');
    if (row) {
        row.remove();
        const container = document.getElementById('settings-slots-container');
        if (container) {
            Array.from(container.children).forEach((child, index) => {
                const span = child.querySelector('span');
                if (span) span.textContent = `#${index + 1}`;
            });
        }
    }
}

async function saveSettingsForm(e) {
    e.preventDefault();
    const dayElements = document.querySelectorAll('input[name="settings-days"]:checked');
    const slotElements = document.querySelectorAll('input[name="settings-time-slot"]');
    
    const days = Array.from(dayElements).map(el => el.value);
    const time_slots = Array.from(slotElements).map(el => el.value.trim()).filter(val => val !== '');
    
    if (days.length === 0) {
        showToast('Please select at least one active day', 'warning');
        return;
    }
    if (time_slots.length === 0) {
        showToast('Please add at least one time slot', 'warning');
        return;
    }
    
    try {
        const res = await API_METHODS.saveSettings({ 
            days, 
            time_slots,
            start_time: document.getElementById('gen-start-time').value,
            duration: parseInt(document.getElementById('gen-duration').value) || 60,
            count: parseInt(document.getElementById('gen-count').value) || 7,
            period_break: parseInt(document.getElementById('gen-period-break').value) || 0,
            short_break_after: parseInt(document.getElementById('gen-short-break-after').value) || 0,
            short_break_duration: parseInt(document.getElementById('gen-short-break-duration').value) || 0,
            short_break_2_after: parseInt(document.getElementById('gen-short-break-2-after').value) || 0,
            short_break_2_duration: parseInt(document.getElementById('gen-short-break-2-duration').value) || 0,
            lunch_after: parseInt(document.getElementById('gen-lunch-after').value) || 0,
            lunch_duration: parseInt(document.getElementById('gen-lunch-duration').value) || 0
        });
        DAYS.length = 0;
        DAYS.push(...res.days);
        TIME_SLOTS.length = 0;
        TIME_SLOTS.push(...res.time_slots);
        state.settings = res;
        
        showToast('Timetable settings updated successfully!', 'success');
        
        // Reload appropriate view
        if (state.page === 'data') {
            await renderDataManagement(document.getElementById('page-container'));
        } else if (state.page === 'settings') {
            await renderSettingsTab(document.getElementById('settings-page-content'));
        }
    } catch (err) {
        showToast('Failed to save settings: ' + err.message, 'error');
    }
}

/* ═══════════════════════════════════════════════════════════
   DELEGATED EVENT WIRING (CSP-SAFE, NO INLINE HANDLERS)
   ═══════════════════════════════════════════════════════════ */

function setupDelegatedEventListeners() {
    const modalOverlay = document.getElementById('modal-overlay');
    if (modalOverlay) {
        modalOverlay.addEventListener('click', (event) => {
            if (event.target === modalOverlay) {
                closeModal(event);
            }
        });
    }

    document.addEventListener('click', (event) => {
        const navBtn = event.target.closest('[data-nav]');
        if (navBtn) {
            navigateTo(navBtn.dataset.nav);
            return;
        }

        const navTabEl = event.target.closest('[data-nav-tab]');
        if (navTabEl) {
            navigateToDataTab(navTabEl.dataset.navTab);
            return;
        }

        const switchTabEl = event.target.closest('[data-switch-tab]');
        if (switchTabEl) {
            switchDataTab(switchTabEl.dataset.switchTab);
            return;
        }

        const actionEl = event.target.closest('[data-action]');
        if (!actionEl) return;

        const action = actionEl.dataset.action;
        const id = actionEl.dataset.id ? Number(actionEl.dataset.id) : undefined;

        switch (action) {
            case 'retry-page': renderPage(actionEl.dataset.page); break;
            case 'view-timetable': viewTimetableById(id); break;
            case 'open-faculty-modal': openFacultyModal(id); break;
            case 'open-subject-modal': openSubjectModal(id); break;
            case 'open-room-modal': openRoomModal(id); break;
            case 'open-class-modal': openClassModal(id); break;
            case 'open-fs-modal': openFacultySubjectModal(id); break;
            case 'open-cs-modal': openClassSubjectModal(id); break;
            case 'delete-entity': deleteEntity(actionEl.dataset.entity, id); break;
            case 'delete-fs': deleteFacultySubject(id); break;
            case 'delete-cs': deleteClassSubject(id); break;
            case 'close-modal': closeModal(); break;
            case 'start-generation': startGeneration(); break;
            case 'print-page': window.print(); break;
            case 'delete-timetable-view': deleteTimetableFromView(); break;
            case 'open-delete-all-modal': openDeleteAllConfirmationModal(); break;
            case 'confirm-delete-all': confirmDeleteAllTimetables(); break;
            case 'export-csv': exportCSV(); break;
            case 'export-print': exportPrint(); break;
            case 'export-json': exportJSON(); break;
            case 'auto-gen-slots': runAutoGenerateSlots(); break;
            case 'add-time-slot': addTimeSlotRow(); break;
            case 'remove-time-slot': removeTimeSlotRow(actionEl); break;
        }
    });

    document.addEventListener('submit', (event) => {
        const form = event.target.closest('form[data-form]');
        if (!form) return;

        const formType = form.dataset.form;
        const id = form.dataset.id ? Number(form.dataset.id) : null;

        switch (formType) {
            case 'faculty': saveFaculty(event, id); break;
            case 'subject': saveSubject(event, id); break;
            case 'room': saveRoom(event, id); break;
            case 'class': saveClass(event, id); break;
            case 'faculty-subject': saveFacultySubject(event, id); break;
            case 'class-subject': saveClassSubject(event, id); break;
            case 'settings': saveSettingsForm(event); break;
        }
    });

    document.addEventListener('change', (event) => {
        const target = event.target;
        if (!target) return;

        if (target.id === 'r-lab') {
            const container = document.getElementById('lab-fields-container');
            if (container) container.style.display = target.checked ? 'block' : 'none';
        } else if (target.id === 'tt-selector') {
            onTimetableSelect(target.value);
        } else if (target.id === 'tt-class-filter') {
            onClassFilter(target.value);
        } else if (target.id === 'conflict-tt-select') {
            analyzeConflicts(target.value);
        }
    });

    document.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter' && event.key !== ' ') return;
        const interactive = event.target.closest('[role="button"][tabindex="0"]');
        if (!interactive) return;
        if (interactive.matches('[data-nav], [data-nav-tab], [data-action]')) {
            event.preventDefault();
            interactive.click();
        }
    });
}

/* ═══════════════════════════════════════════════════════════
   INITIALIZATION
   ═══════════════════════════════════════════════════════════ */

document.addEventListener('DOMContentLoaded', async () => {
    setupDelegatedEventListeners();
    try {
        const settings = await API_METHODS.getSettings();
        DAYS.length = 0;
        DAYS.push(...settings.days);
        TIME_SLOTS.length = 0;
        TIME_SLOTS.push(...settings.time_slots);
        state.settings = settings;
    } catch (e) {
        console.error('Failed to load initial settings from server:', e);
    }
    navigateTo('dashboard');
});
