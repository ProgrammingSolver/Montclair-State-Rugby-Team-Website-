/*ADMIN PAGE*/

function keepOneAdminSection(sectionId) {
  const sections = document.querySelectorAll(`#${sectionId}`);
  sections.forEach((section, index) => {
    if (index > 0) section.remove();
  });
}

keepOneAdminSection("admin-news");
keepOneAdminSection("admin-settings");

const PER_PAGE = 25;

let currentPage = 1;
let editingEventId = null;

const loginSection = document.getElementById("loginSection");
const adminDashboard = document.getElementById("adminDashboard");
const adminNavInfo = document.getElementById("adminNavInfo");
const backHomeButton = document.getElementById("backHomeButton");

const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content;

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const isFormData = options.body instanceof FormData;

  if (options.body != null && !isFormData && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (csrfToken) {
    headers.set("X-CSRF-Token", csrfToken);
  }

  const response = await fetch(path, {
    credentials: "same-origin",
    ...options,
    headers
  });

  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    const error = new Error(data.error || "Request failed");
    error.status = response.status;

  //if session expired(401), redirect to login page
  if (error.status === 401 && path!== "/api/admin/login" && path!== "/api/admin/me") {
    showLogin();
    const errorBox = document.getElementById("loginError");
    if (errorBox) {
      errorBox.textContent = "Session expired due to inactivity. Please log in again.";
      errorBox.classList.remove("d-none");
    }
  }
    throw error;
  }

  return data;
}


function showError(element, message) {
  element.textContent = message;
  element.classList.remove("d-none");
}


function showSuccess(element, message) {
  element.textContent = message;
  element.classList.remove("d-none");
}


function showLogin() {
  adminDashboard.classList.add("d-none");
  adminNavInfo.classList.add("d-none");
  backHomeButton.classList.remove("d-none");
  loginSection.classList.remove("d-none");
}


function showDashboard(email) {
  loginSection.classList.add("d-none");
  backHomeButton.classList.add("d-none");
  document.getElementById("adminEmail").textContent = email;
  adminNavInfo.classList.remove("d-none");
  adminDashboard.classList.remove("d-none");
  loadEvents();
  loadSeasonRecords();
  loadSubmissions(1);
  refreshManagedLists().catch(error => console.error(error));
}


function formatSubmittedAt(isoString) {
  if (!isoString) {
    return "";
  }

  const hasZone = /[zZ]|[+-]\d{2}:\d{2}$/.test(isoString);

  return new Date(hasZone ? isoString : isoString + "Z").toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit"
  });
}


function formatDisplayDate(dateString) {
  const date = new Date(`${dateString}T12:00:00`);
  if (Number.isNaN(date.getTime())) return dateString || "";
  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric"
  });
}


function formatDisplayTime(timeString) {
  if (!timeString) return "";
  if (/^\d{2}:\d{2}/.test(timeString)) {
    const [hours, minutes] = timeString.split(":");
    const date = new Date();
    date.setHours(Number(hours), Number(minutes), 0, 0);
    return date.toLocaleTimeString("en-US", {
      hour: "numeric",
      minute: "2-digit"
    });
  }
  return timeString;
}


function cell(text) {
  const td = document.createElement("td");
  td.textContent = text || "";
  return td;
}


/*EVENTS*/

function syncEventTypeFields() {
  const isGame = document.getElementById("eventType").value === "game";
  const homeAwayGroup = document.getElementById("homeAwayGroup");
  const opponentLabel = document.getElementById("eventOpponentLabel");
  const opponent = document.getElementById("eventOpponent");
  const homeAway = document.getElementById("eventHomeAway");

  homeAwayGroup.classList.toggle("d-none", !isGame);
  homeAway.required = isGame;
  opponent.required = isGame;
  opponentLabel.textContent = isGame ? "Opposing Team" : "Session Name (optional)";
  if (!isGame) {
    homeAway.value = "home";
  }
}


function resetEventForm() {
  editingEventId = null;
  document.getElementById("eventForm").reset();
  document.getElementById("eventId").value = "";
  document.getElementById("eventFormTitle").textContent = "Add Event";
  document.getElementById("eventSubmitButton").textContent = "Add Event";
  document.getElementById("eventCancelEdit").classList.add("d-none");
  syncEventTypeFields();
}


function fillEventForm(event) {
  editingEventId = event.EventID;
  document.getElementById("eventId").value = event.EventID;
  document.getElementById("eventType").value = event.EventType;
  document.getElementById("eventHomeAway").value = event.HomeAway || "home";
  document.getElementById("eventStatus").value = event.Status;
  document.getElementById("eventOpponent").value = event.Opponent || "";
  document.getElementById("eventLocation").value = event.Location || "";
  document.getElementById("eventDate").value = event.EventDate || "";
  document.getElementById("eventTime").value = (event.EventTime || "").slice(0, 5);
  document.getElementById("eventFormTitle").textContent = "Edit Event";
  document.getElementById("eventSubmitButton").textContent = "Save Changes";
  document.getElementById("eventCancelEdit").classList.remove("d-none");
  syncEventTypeFields();
  document.getElementById("admin-schedule").scrollIntoView({ behavior: "smooth" });
}


function renderEvents(events) {
  const body = document.getElementById("eventsBody");
  body.replaceChildren();

  if (!events.length) {
    const row = document.createElement("tr");
    const empty = cell("No events yet. Add a practice or game above.");
    empty.colSpan = 8;
    empty.className = "text-center text-muted py-4";
    row.appendChild(empty);
    body.appendChild(row);
    return;
  }

  events.forEach(event => {
    const row = document.createElement("tr");
    row.appendChild(cell(formatDisplayDate(event.EventDate)));
    row.appendChild(cell(formatDisplayTime(event.EventTime)));
    row.appendChild(cell(event.EventType === "game" ? "Game" : "Practice"));
    row.appendChild(cell(event.Opponent || ""));
    row.appendChild(cell(
      event.EventType === "game"
        ? (event.HomeAway === "away" ? "Away" : "Home")
        : "—"
    ));
    row.appendChild(cell(
      event.Status.charAt(0).toUpperCase() + event.Status.slice(1)
    ));
    row.appendChild(cell(event.Location || ""));

    const actions = document.createElement("td");
    const editButton = document.createElement("button");
    editButton.className = "btn btn-outline-primary btn-sm me-2";
    editButton.textContent = "Edit";
    editButton.addEventListener("click", () => fillEventForm(event));

    const deleteButton = document.createElement("button");
    deleteButton.className = "btn btn-outline-danger btn-sm";
    deleteButton.textContent = "Delete";
    deleteButton.addEventListener("click", () => deleteEvent(event));

    actions.appendChild(editButton);
    actions.appendChild(deleteButton);
    row.appendChild(actions);
    body.appendChild(row);
  });
}


async function loadEvents() {
  const errorBox = document.getElementById("eventsError");
  errorBox.classList.add("d-none");

  try {
    const data = await api("/api/admin/events");
    renderEvents(data.events || []);
  } catch (error) {
    if (error.status === 401) {
      showLogin();
      return;
    }
    showError(errorBox, error.message);
  }
}


async function deleteEvent(event) {
  if (!confirm(`Delete this ${event.EventType}? This cannot be undone.`)) {
    return;
  }

  try {
    await api(`/api/admin/events/${encodeURIComponent(event.EventID)}`, {
      method: "DELETE"
    });
    if (editingEventId === event.EventID) {
      resetEventForm();
    }
    loadEvents();
  } catch (error) {
    if (error.status === 401) {
      showLogin();
      return;
    }
    showError(document.getElementById("eventsError"), error.message);
  }
}


document.getElementById("eventType").addEventListener("change", syncEventTypeFields);
document.getElementById("eventCancelEdit").addEventListener("click", resetEventForm);

document.getElementById("eventForm").addEventListener("submit", async event => {
  event.preventDefault();

  const errorBox = document.getElementById("eventsError");
  const successBox = document.getElementById("eventsSuccess");
  errorBox.classList.add("d-none");
  successBox.classList.add("d-none");

  const payload = {
    EventType: document.getElementById("eventType").value,
    HomeAway: document.getElementById("eventHomeAway").value,
    Status: document.getElementById("eventStatus").value,
    Opponent: document.getElementById("eventOpponent").value,
    Location: document.getElementById("eventLocation").value,
    EventDate: document.getElementById("eventDate").value,
    EventTime: document.getElementById("eventTime").value
  };

  try {
    if (editingEventId) {
      await api(`/api/admin/events/${encodeURIComponent(editingEventId)}`, {
        method: "PUT",
        body: JSON.stringify(payload)
      });
      showSuccess(successBox, "Event updated.");
    } else {
      await api("/api/admin/events", {
        method: "POST",
        body: JSON.stringify(payload)
      });
      showSuccess(successBox, "Event added.");
    }
    resetEventForm();
    loadEvents();
  } catch (error) {
    if (error.status === 401) {
      showLogin();
      return;
    }
    showError(errorBox, error.message);
  }
});


/*SEASON RECORDS*/

let editingSeasonRecordId = null;

function currentAcademicStartYear(today = new Date()) {
  return today.getMonth() >= 7 ? today.getFullYear() : today.getFullYear() - 1;
}

function populateSeasonLabelOptions() {
  const select = document.getElementById("seasonLabel");
  if (!select) return;

  const earliestStart = 1997;
  const latestStart = currentAcademicStartYear();
  const previousValue = select.value;

  select.replaceChildren();

  const placeholder = document.createElement("option");
  placeholder.value = "";
  placeholder.textContent = "Select a season...";
  select.appendChild(placeholder);

  for (let startYear = latestStart; startYear >= earliestStart; startYear -= 1) {
    const label = `${startYear}-${startYear + 1}`;
    const option = document.createElement("option");
    option.value = label;
    option.textContent = label;
    select.appendChild(option);
  }

  if (previousValue && [...select.options].some(option => option.value === previousValue)) {
    select.value = previousValue;
  }
}

function resetSeasonRecordForm() {
  editingSeasonRecordId = null;
  document.getElementById("seasonRecordForm").reset();
  document.getElementById("seasonRecordId").value = "";
  document.getElementById("seasonRecordFormTitle").textContent = "Add Season Record";
  document.getElementById("seasonRecordSubmitButton").textContent = "Add Season Record";
  document.getElementById("seasonRecordCancelEdit").classList.add("d-none");
  populateSeasonLabelOptions();
}

function fillSeasonRecordForm(record) {
  editingSeasonRecordId = record.RecordID;
  document.getElementById("seasonRecordId").value = record.RecordID;
  populateSeasonLabelOptions();
  const seasonSelect = document.getElementById("seasonLabel");
  if (
    record.SeasonLabel &&
    ![...seasonSelect.options].some(option => option.value === record.SeasonLabel)
  ) {
    const option = document.createElement("option");
    option.value = record.SeasonLabel;
    option.textContent = record.SeasonLabel;
    seasonSelect.appendChild(option);
  }
  seasonSelect.value = record.SeasonLabel || "";
  document.getElementById("seasonWins").value = record.Wins;
  document.getElementById("seasonLosses").value = record.Losses;
  document.getElementById("seasonRecordFormTitle").textContent = "Edit Season Record";
  document.getElementById("seasonRecordSubmitButton").textContent = "Save Changes";
  document.getElementById("seasonRecordCancelEdit").classList.remove("d-none");
  document.getElementById("admin-season-records").scrollIntoView({ behavior: "smooth" });
}

function renderSeasonRecords(records) {
  const body = document.getElementById("seasonRecordsBody");
  body.replaceChildren();

  if (!records.length) {
    const row = document.createElement("tr");
    const empty = cell("No season records yet.");
    empty.colSpan = 4;
    empty.className = "text-center text-muted py-4";
    row.appendChild(empty);
    body.appendChild(row);
    return;
  }

  records.forEach(record => {
    const row = document.createElement("tr");
    row.appendChild(cell(record.SeasonLabel));
    row.appendChild(cell(String(record.Wins)));
    row.appendChild(cell(String(record.Losses)));

    const actions = document.createElement("td");
    const editButton = document.createElement("button");
    editButton.className = "btn btn-outline-primary btn-sm me-2";
    editButton.textContent = "Edit";
    editButton.addEventListener("click", () => fillSeasonRecordForm(record));

    const deleteButton = document.createElement("button");
    deleteButton.className = "btn btn-outline-danger btn-sm";
    deleteButton.textContent = "Delete";
    deleteButton.addEventListener("click", () => deleteSeasonRecord(record));

    actions.appendChild(editButton);
    actions.appendChild(deleteButton);
    row.appendChild(actions);
    body.appendChild(row);
  });
}

async function loadSeasonRecords() {
  const errorBox = document.getElementById("seasonRecordsError");
  errorBox.classList.add("d-none");

  try {
    const data = await api("/api/admin/season-records");
    renderSeasonRecords(data.records || []);
  } catch (error) {
    if (error.status === 401) {
      showLogin();
      return;
    }
    showError(errorBox, error.message);
  }
}

async function deleteSeasonRecord(record) {
  if (!confirm(`Delete the ${record.SeasonLabel} record? This cannot be undone.`)) {
    return;
  }

  try {
    await api(`/api/admin/season-records/${encodeURIComponent(record.RecordID)}`, {
      method: "DELETE"
    });
    if (editingSeasonRecordId === record.RecordID) {
      resetSeasonRecordForm();
    }
    loadSeasonRecords();
  } catch (error) {
    if (error.status === 401) {
      showLogin();
      return;
    }
    showError(document.getElementById("seasonRecordsError"), error.message);
  }
}

document.getElementById("seasonRecordCancelEdit").addEventListener("click", resetSeasonRecordForm);

document.getElementById("seasonRecordForm").addEventListener("submit", async event => {
  event.preventDefault();

  const errorBox = document.getElementById("seasonRecordsError");
  const successBox = document.getElementById("seasonRecordsSuccess");
  errorBox.classList.add("d-none");
  successBox.classList.add("d-none");

  const payload = {
    SeasonLabel: document.getElementById("seasonLabel").value.trim(),
    Wins: document.getElementById("seasonWins").value,
    Losses: document.getElementById("seasonLosses").value
  };

  try {
    if (editingSeasonRecordId) {
      await api(`/api/admin/season-records/${encodeURIComponent(editingSeasonRecordId)}`, {
        method: "PUT",
        body: JSON.stringify(payload)
      });
      showSuccess(successBox, "Season record updated.");
    } else {
      await api("/api/admin/season-records", {
        method: "POST",
        body: JSON.stringify(payload)
      });
      showSuccess(successBox, "Season record added.");
    }
    resetSeasonRecordForm();
    loadSeasonRecords();
  } catch (error) {
    if (error.status === 401) {
      showLogin();
      return;
    }
    showError(errorBox, error.message);
  }
});


/*SUBMISSIONS*/

function renderSubmissions(data) {
  const body = document.getElementById("submissionsBody");
  body.replaceChildren();

  document.getElementById("submissionCount").textContent =
    `${data.total} total submission${data.total === 1 ? "" : "s"}`;

  if (data.submissions.length === 0) {
    const row = document.createElement("tr");
    const empty = cell("No submissions yet.");
    empty.colSpan = 7;
    empty.className = "text-center text-muted py-4";
    row.appendChild(empty);
    body.appendChild(row);
  }

  data.submissions.forEach(submission => {
    const row = document.createElement("tr");

    row.appendChild(cell(formatSubmittedAt(submission.SubmittedAt)));
    row.appendChild(cell(submission.FullName));

    const emailCell = document.createElement("td");
    const emailLink = document.createElement("a");
    emailLink.href = `mailto:${submission.Email}`;
    emailLink.textContent = submission.Email;
    emailCell.appendChild(emailLink);
    row.appendChild(emailCell);

    row.appendChild(cell(submission.Position));
    row.appendChild(cell(submission.ExperienceLevel));

    const commentsCell = cell(submission.Comments || "");
    commentsCell.className = "comments-cell";
    row.appendChild(commentsCell);

    const actionsCell = document.createElement("td");
    const deleteButton = document.createElement("button");
    deleteButton.className = "btn btn-outline-danger btn-sm";
    deleteButton.textContent = "Delete";
    deleteButton.addEventListener("click", () => deleteSubmission(submission));
    actionsCell.appendChild(deleteButton);
    row.appendChild(actionsCell);

    body.appendChild(row);
  });

  const pages = Math.max(data.pages, 1);
  document.getElementById("pageInfo").textContent = `Page ${data.page} of ${pages}`;
  document.getElementById("prevPage").disabled = data.page <= 1;
  document.getElementById("nextPage").disabled = data.page >= pages;
}


async function loadSubmissions(page) {
  const errorBox = document.getElementById("submissionsError");
  errorBox.classList.add("d-none");

  try {
    const data = await api(`/api/admin/recruitment?page=${page}&per_page=${PER_PAGE}`);
    currentPage = data.page;
    renderSubmissions(data);
  } catch (error) {
    if (error.status === 401) {
      showLogin();
      return;
    }
    showError(errorBox, error.message);
  }
}


async function deleteSubmission(submission) {
  if (!confirm(`Delete the submission from ${submission.FullName}? This cannot be undone.`)) {
    return;
  }

  try {
    await api(`/api/admin/recruitment/${encodeURIComponent(submission.SubmissionID)}`, {
      method: "DELETE"
    });
    loadSubmissions(currentPage);
  } catch (error) {
    if (error.status === 401) {
      showLogin();
      return;
    }
    showError(document.getElementById("submissionsError"), error.message);
  }
}


/*LOGIN / LOGOUT*/

document.getElementById("loginForm").addEventListener("submit", async event => {
  event.preventDefault();

  const errorBox = document.getElementById("loginError");
  errorBox.classList.add("d-none");

  try {
    await api("/api/admin/login", {
      method: "POST",
      body: JSON.stringify({
        Email: document.getElementById("loginEmail").value,
        Password: document.getElementById("loginPassword").value
      })
    });
    event.target.reset();
    window.location.reload();
  } catch (error) {
    showError(errorBox, error.message);
  }
});


document.getElementById("logoutButton").addEventListener("click", async () => {
  await api("/api/admin/logout", { method: "POST" }).catch(() => {});
  showLogin();
});


document.getElementById("prevPage").addEventListener("click", () => loadSubmissions(currentPage - 1));
document.getElementById("nextPage").addEventListener("click", () => loadSubmissions(currentPage + 1));



/* SITE CONTENT MANAGEMENT */

let editingNewsId = null;
let editingProfileId = null;
let editingAlumniId = null;
let newsArticles = [];
let staffProfiles = [];
let alumniProfiles = [];

function byId(id) {
  return document.getElementById(id);
}

function renderManagedRows(items, key, label) {
  if (!items.length) return '<p class="text-muted mb-0">No entries yet.</p>';

  return items.map(item => `
    <div class="d-flex justify-content-between align-items-center gap-3 border rounded p-2 mb-2">
      <span>${label(item)}</span>
      <div class="d-flex gap-2 flex-shrink-0">
        ${key === 'ArticleID'
          ? `<button class="btn btn-sm btn-outline-primary" type="button" data-edit-news="${escapeAdmin(item[key])}">Edit</button>`
          : ''}
        ${key === 'ProfileID'
          ? `<button class="btn btn-sm btn-outline-primary" type="button" data-edit-profile="${escapeAdmin(item[key])}">Edit</button>`
          : ''}
        ${key === 'AlumniID'
          ? `<button class="btn btn-sm btn-outline-primary" type="button" data-edit-alumni="${escapeAdmin(item[key])}">Edit</button>`
          : ''}
        <button class="btn btn-sm btn-outline-danger" type="button"
          data-delete="${key}" data-id="${escapeAdmin(item[key])}">Delete</button>
      </div>
    </div>`).join('');
}

function showManagedError(targetId, error) {
  const target = byId(targetId);
  if (!target) return;
  target.textContent = error?.message || 'Unable to load this section.';
  target.classList.remove('d-none');
}

function clearManagedError(targetId) {
  const target = byId(targetId);
  if (!target) return;
  target.textContent = '';
  target.classList.add('d-none');
}

function setManagedImagePreview(targetId, imageUrl, altText = 'Current image') {
  const target = byId(targetId);
  if (!target) return;

  target.replaceChildren();
  if (!imageUrl) {
    const empty = document.createElement('p');
    empty.className = 'text-muted small mb-0';
    empty.textContent = 'No image uploaded yet.';
    target.appendChild(empty);
    return;
  }

  const image = document.createElement('img');
  image.src = imageUrl;
  image.alt = altText;
  image.loading = 'lazy';
  image.className = 'img-fluid rounded';
  target.appendChild(image);
}

async function loadManagedSection(path, listId, errorId, collectionName, key, label) {
  clearManagedError(errorId);
  try {
    const data = await api(path);
    const items = Array.isArray(data[collectionName]) ? data[collectionName] : [];
    if (collectionName === 'articles') newsArticles = items;
    if (collectionName === 'profiles') staffProfiles = items;
    if (collectionName === 'alumni') alumniProfiles = items;
    byId(listId).innerHTML = renderManagedRows(items, key, label);
    return data;
  } catch (error) {
    byId(listId).innerHTML = '';
    showManagedError(errorId, error);
    throw error;
  }
}

async function refreshManagedLists() {
  const results = await Promise.allSettled([
    loadManagedSection('/api/admin/staff-profiles', 'profilesAdminList', 'profilesAdminError', 'profiles', 'ProfileID', item => `${escapeAdmin(item.Name)} · ${escapeAdmin(item.Role)}${item.Position ? ' · ' + escapeAdmin(item.Position) : ''}`),
    loadManagedSection('/api/admin/alumni', 'alumniAdminList', 'alumniAdminError', 'alumni', 'AlumniID', item => `${escapeAdmin(item.Name)} · ${escapeAdmin(item.GraduationYear)}`),
    loadManagedSection('/api/admin/news', 'newsAdminList', 'newsAdminError', 'articles', 'ArticleID', item => `${escapeAdmin(item.Title)} · ${item.Published ? 'Published' : 'Draft'}`),
    api('/api/admin/staff'),
    api('/api/admin/site-settings')
  ]);

  const staff = results[3];
  if (staff.status === 'fulfilled') {
    const fields = [
      ['PresidentName', 'presidentName', 'PresidentImage', 'presidentImagePreview', 'President'],
      ['CoachName', 'coachName', 'CoachImage', 'coachImagePreview', 'Coach'],
      ['CaptainName', 'captainName', 'CaptainImage', 'captainImagePreview', 'Captain']
    ];
    fields.forEach(([nameKey, nameId, imageKey, previewId, label]) => {
      byId(nameId).value = staff.value[nameKey] || '';
      setManagedImagePreview(previewId, staff.value[imageKey] || '', `Current ${label.toLowerCase()} photo`);
    });
  } else {
    ['presidentError', 'coachError', 'captainError'].forEach(id => showManagedError(id, staff.reason));
  }

  const settings = results[4];
  if (settings.status === 'fulfilled') {
    byId('instagramUrl').value = settings.value.instagram_url || '';
    setManagedImagePreview('logoImagePreview', settings.value.logo_url || '', 'Current website logo');
    setManagedImagePreview('heroImagePreview', settings.value.hero_image_url || '', 'Current homepage background photo');
    setManagedImagePreview('aboutImagePreview', settings.value.about_image_url || '', 'Current team action photo');
    clearManagedError('settingsError');
  } else {
    showManagedError('settingsError', settings.reason);
  }

  if (results.some(result => result.status === 'rejected' && result.reason?.status === 401)) showLogin();
}

function escapeAdmin(value) {
  const element = document.createElement('span');
  element.textContent = value == null ? '' : String(value);
  return element.innerHTML;
}

async function deleteManaged(type, id) {
  if (!confirm('Delete this item? This cannot be undone.')) return false;
  await api(`/api/admin/${type}/${encodeURIComponent(id)}`, { method: 'DELETE' });
  await refreshManagedLists();
  return true;
}

function resetProfileForm() {
  editingProfileId = null;
  byId('profileForm').reset();
  byId('profileId').value = '';
  byId('profileOrder').value = '0';
  byId('profileSubmitButton').textContent = 'Add Profile';
  byId('profileCancelEdit').classList.add('d-none');
  setManagedImagePreview('profileImagePreview', '');
}

function startProfileEdit(profile) {
  editingProfileId = profile.ProfileID;
  byId('profileId').value = profile.ProfileID;
  byId('profileName').value = profile.Name || '';
  byId('profileRole').value = profile.Role || 'player';
  byId('profilePosition').value = profile.Position || '';
  byId('profileEmail').value = profile.Email || '';
  byId('profileImage').value = '';
  byId('profileOrder').value = profile.SortOrder ?? 0;
  byId('profileSubmitButton').textContent = 'Save Changes';
  byId('profileCancelEdit').classList.remove('d-none');
  setManagedImagePreview('profileImagePreview', profile.ImageURL || '', 'Current profile photo');
  byId('admin-profiles').scrollIntoView({ behavior: 'smooth' });
}

byId('profileCancelEdit').addEventListener('click', resetProfileForm);

byId('profileForm').addEventListener('submit', async event => {
  event.preventDefault();
  clearManagedError('profilesAdminError');

  const formData = new FormData();
  formData.append('Name', byId('profileName').value);
  formData.append('Role', byId('profileRole').value);
  formData.append('Position', byId('profilePosition').value);
  formData.append('Email', byId('profileEmail').value);
  formData.append('SortOrder', byId('profileOrder').value);
  const imageFile = byId('profileImage').files[0];
  if (imageFile) formData.append('image', imageFile);

  try {
    if (editingProfileId) {
      await api(`/api/admin/staff-profiles/${encodeURIComponent(editingProfileId)}`, {
        method: 'PUT',
        body: formData
      });
    } else {
      await api('/api/admin/staff-profiles', { method: 'POST', body: formData });
    }
    resetProfileForm();
    await refreshManagedLists();
  } catch (error) {
    showManagedError('profilesAdminError', error);
  }
});

function resetAlumniForm() {
  editingAlumniId = null;
  byId('alumniForm').reset();
  byId('alumniId').value = '';
  byId('alumniSubmitButton').textContent = 'Add Alumni';
  byId('alumniCancelEdit').classList.add('d-none');
  setManagedImagePreview('alumniImagePreview', '');
}

function startAlumniEdit(alumni) {
  editingAlumniId = alumni.AlumniID;
  byId('alumniId').value = alumni.AlumniID;
  byId('alumniName').value = alumni.Name || '';
  byId('alumniYear').value = alumni.GraduationYear || '';
  byId('alumniPosition').value = alumni.Position || '';
  byId('alumniBio').value = alumni.Bio || '';
  byId('alumniImage').value = '';
  byId('alumniSubmitButton').textContent = 'Save Changes';
  byId('alumniCancelEdit').classList.remove('d-none');
  setManagedImagePreview('alumniImagePreview', alumni.ImageURL || '', 'Current alumni photo');
  byId('admin-alumni').scrollIntoView({ behavior: 'smooth' });
}

byId('alumniCancelEdit').addEventListener('click', resetAlumniForm);

byId('alumniForm').addEventListener('submit', async event => {
  event.preventDefault();
  clearManagedError('alumniAdminError');

  const formData = new FormData();
  formData.append('Name', byId('alumniName').value);
  formData.append('GraduationYear', byId('alumniYear').value);
  formData.append('Position', byId('alumniPosition').value);
  formData.append('Bio', byId('alumniBio').value);
  const imageFile = byId('alumniImage').files[0];
  if (imageFile) formData.append('image', imageFile);

  try {
    if (editingAlumniId) {
      await api(`/api/admin/alumni/${encodeURIComponent(editingAlumniId)}`, {
        method: 'PUT',
        body: formData
      });
    } else {
      await api('/api/admin/alumni', { method: 'POST', body: formData });
    }
    resetAlumniForm();
    await refreshManagedLists();
  } catch (error) {
    showManagedError('alumniAdminError', error);
  }
});

function resetNewsForm() {
  editingNewsId = null;
  byId('newsForm').reset();
  byId('newsId').value = '';
  byId('newsPublished').checked = true;
  byId('newsSubmitButton').textContent = 'Publish Article';
  byId('newsCancelEdit').classList.add('d-none');
  setManagedImagePreview('newsImagePreview', '');
}

function startNewsEdit(article) {
  editingNewsId = article.ArticleID;
  byId('newsId').value = article.ArticleID;
  byId('newsTitle').value = article.Title || '';
  byId('newsSummary').value = article.Summary || '';
  byId('newsBody').value = article.Body || '';
  byId('newsPublished').checked = !!article.Published;
  byId('newsImage').value = '';
  byId('newsSubmitButton').textContent = 'Save Changes';
  byId('newsCancelEdit').classList.remove('d-none');
  setManagedImagePreview('newsImagePreview', article.ImageURL || '', 'Current article photo');
  byId('admin-news').scrollIntoView({ behavior: 'smooth' });
}

byId('newsCancelEdit').addEventListener('click', resetNewsForm);

byId('newsForm').addEventListener('submit', async event => {
  event.preventDefault();
  clearManagedError('newsAdminError');

  const formData = new FormData();
  formData.append('Title', byId('newsTitle').value);
  formData.append('Summary', byId('newsSummary').value);
  formData.append('Body', byId('newsBody').value);
  formData.append('Published', byId('newsPublished').checked ? 'true' : 'false');
  const imageFile = byId('newsImage').files[0];
  if (imageFile) formData.append('image', imageFile);

  try {
    if (editingNewsId) {
      await api(`/api/admin/news/${encodeURIComponent(editingNewsId)}`, {
        method: 'PUT',
        body: formData
      });
    } else {
      await api('/api/admin/news', { method: 'POST', body: formData });
    }
    resetNewsForm();
    await refreshManagedLists();
  } catch (error) {
    showManagedError('newsAdminError', error);
  }
});

function previewSelectedImage(inputId, previewId, altText) {
  const input = byId(inputId);
  const preview = byId(previewId);
  if (!input || !preview) return;

  input.addEventListener('change', () => {
    const file = input.files && input.files[0];
    if (!file) return;
    const acceptedTypes = ['image/jpeg', 'image/png', 'image/webp'];
    if (!acceptedTypes.includes(file.type)) {
      input.value = '';
      setManagedImagePreview(previewId, '');
      return;
    }

    const imageUrl = URL.createObjectURL(file);
    setManagedImagePreview(previewId, imageUrl, altText);
    const image = preview.querySelector('img');
    if (image) {
      image.addEventListener('load', () => URL.revokeObjectURL(imageUrl), { once: true });
      image.addEventListener('error', () => URL.revokeObjectURL(imageUrl), { once: true });
    }
  });
}

previewSelectedImage('profileImage', 'profileImagePreview', 'Selected profile photo');
previewSelectedImage('alumniImage', 'alumniImagePreview', 'Selected alumni photo');
previewSelectedImage('newsImage', 'newsImagePreview', 'Selected article photo');
previewSelectedImage('logoImage', 'logoImagePreview', 'Selected website logo');
previewSelectedImage('aboutImage', 'aboutImagePreview', 'Selected team action photo');
previewSelectedImage('heroImage', 'heroImagePreview', 'Selected homepage background photo');
previewSelectedImage('presidentImage', 'presidentImagePreview', 'Selected president photo');
previewSelectedImage('coachImage', 'coachImagePreview', 'Selected coach photo');
previewSelectedImage('captainImage', 'captainImagePreview', 'Selected captain photo');

const staffFormConfigs = [
  { role: 'president', nameId: 'presidentName', imageId: 'presidentImage', imageButtonId: 'presidentImageUpload', errorId: 'presidentError', successId: 'presidentSuccess', previewId: 'presidentImagePreview', label: 'President' },
  { role: 'coach', nameId: 'coachName', imageId: 'coachImage', imageButtonId: 'coachImageUpload', errorId: 'coachError', successId: 'coachSuccess', previewId: 'coachImagePreview', label: 'Coach' },
  { role: 'captain', nameId: 'captainName', imageId: 'captainImage', imageButtonId: 'captainImageUpload', errorId: 'captainError', successId: 'captainSuccess', previewId: 'captainImagePreview', label: 'Captain' }
];

async function saveStaffNames() {
  const payload = {
    PresidentName: byId('presidentName').value,
    CoachName: byId('coachName').value,
    CaptainName: byId('captainName').value
  };
  return api('/api/admin/staff', {
    method: 'PUT',
    body: JSON.stringify(payload)
  });
}

staffFormConfigs.forEach(config => {
  byId(`${config.role}Form`).addEventListener('submit', async event => {
    event.preventDefault();
    byId(config.errorId).classList.add('d-none');
    byId(config.successId).classList.add('d-none');

    try {
      await saveStaffNames();
      showSuccess(byId(config.successId), `${config.label} details saved.`);
    } catch (error) {
      showError(byId(config.errorId), error.message);
    }
  });

  byId(config.imageButtonId).addEventListener('click', async () => {
    const input = byId(config.imageId);
    const file = input.files && input.files[0];
    byId(config.errorId).classList.add('d-none');
    byId(config.successId).classList.add('d-none');

    if (!file) {
      showError(byId(config.errorId), 'Choose a JPG, PNG, or WEBP image first.');
      return;
    }

    const formData = new FormData();
    formData.append('image', file);

    try {
      const data = await api(`/api/admin/staff/${config.role}/image`, {
        method: 'POST',
        body: formData
      });
      setManagedImagePreview(config.previewId, data.imageUrl || '', `Current ${config.label.toLowerCase()} photo`);
      input.value = '';
      showSuccess(byId(config.successId), `${config.label} photo uploaded.`);
    } catch (error) {
      showError(byId(config.errorId), error.message);
    }
  });
});

byId('settingsForm').addEventListener('submit', async event => {
  event.preventDefault();
  const message = byId('settingsMessage');
  const errorBox = byId('settingsError');
  errorBox.classList.add('d-none');
  message.textContent = '';

  const formData = new FormData();
  formData.append('instagram_url', byId('instagramUrl').value);

  const uploads = [
    ['logoImage', 'logo_image'],
    ['heroImage', 'hero_image'],
    ['aboutImage', 'about_image']
  ];
  uploads.forEach(([inputId, fieldName]) => {
    const file = byId(inputId).files[0];
    if (file) formData.append(fieldName, file);
  });

  try {
    await api('/api/admin/site-settings', { method: 'PUT', body: formData });
    uploads.forEach(([inputId]) => { byId(inputId).value = ''; });
    message.textContent = 'Settings saved.';
    message.className = 'text-success mt-3';
    await refreshManagedLists();
  } catch (error) {
    errorBox.textContent = error.message;
    errorBox.classList.remove('d-none');
    message.className = 'mt-3';
  }
});

document.addEventListener('click', event => {
  const button = event.target.closest('button[data-edit-profile]');
  if (!button) return;
  const profile = staffProfiles.find(p => String(p.ProfileID) === button.dataset.editProfile);
  if (profile) startProfileEdit(profile);
});

document.addEventListener('click', event => {
  const button = event.target.closest('button[data-edit-alumni]');
  if (!button) return;
  const alumni = alumniProfiles.find(item => String(item.AlumniID) === button.dataset.editAlumni);
  if (alumni) startAlumniEdit(alumni);
});

document.addEventListener('click', event => {
  const button = event.target.closest('button[data-edit-news]');
  if (!button) return;
  const article = newsArticles.find(a => String(a.ArticleID) === button.dataset.editNews);
  if (article) startNewsEdit(article);
});

document.addEventListener('click', async event => {
  const button = event.target.closest('button[data-delete]');
  if (!button) return;
  const type = { ProfileID: 'staff-profiles', AlumniID: 'alumni', ArticleID: 'news' }[button.dataset.delete];
  if (!type) return;
  try {
    const deleted = await deleteManaged(type, button.dataset.id);
    if (deleted && type === 'news' && String(editingNewsId) === button.dataset.id) resetNewsForm();
    if (deleted && type === 'staff-profiles' && String(editingProfileId) === button.dataset.id) resetProfileForm();
    if (deleted && type === 'alumni' && String(editingAlumniId) === button.dataset.id) resetAlumniForm();
  }
  catch (error) { alert(error.message); }
});

/*INITIALIZE*/

syncEventTypeFields();
populateSeasonLabelOptions();

api("/api/admin/me")
  .then(data => showDashboard(data.Email))
  .catch(() => showLogin());