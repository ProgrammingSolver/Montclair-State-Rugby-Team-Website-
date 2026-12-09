/*
  MSU Rugby Club website

  Schedule and staff load from the API.
  The join form saves the submission for admins, then opens the visitor's email app.
*/

let schedule = [];
let currentScheduleFilter = "all";

function formatDate(dateString) {
  const date = new Date(`${dateString}T12:00:00`);
  if (Number.isNaN(date.getTime())) return "DATE TBA";
  return date.toLocaleDateString("en-US", {
    month: "short", day: "numeric", year: "numeric"
  });
}

function formatTime(timeString) {
  if (!timeString) return "TIME TBA";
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

function mapApiEvent(event) {
  return {
    id: event.EventID,
    type: event.EventType,
    date: event.EventDate,
    time: formatTime(event.EventTime),
    rawTime: event.EventTime || "",
    opponent: event.Opponent,
    homeAway: event.HomeAway,
    location: event.Location,
    status: event.Status,
    result: ""
  };
}

// Sorts oldest to newest: by date first, then by start time on the same day.
function compareEvents(a, b) {
  const dateA = a.date || "9999-12-31";
  const dateB = b.date || "9999-12-31";
  if (dateA !== dateB) return dateA < dateB ? -1 : 1;
  const minutes = value => {
    const match = /^(\d{1,2}):(\d{2})/.exec(value || "");
    return match ? Number(match[1]) * 60 + Number(match[2]) : 24 * 60;
  };
  return minutes(a.rawTime) - minutes(b.rawTime);
}

function getUpcomingEvents() {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  return schedule
    .filter(event => event.status === "scheduled")
    .filter(event => {
      const eventDate = new Date(`${event.date}T12:00:00`);
      return !Number.isNaN(eventDate.getTime()) && eventDate >= today;
    })
    .sort(compareEvents);
}

function renderNextMatch() {
  const container = document.getElementById("nextMatch");
  if (!container) return;
  const nextEvent = getUpcomingEvents()[0];

  if (!nextEvent) {
    container.className = "";
    container.innerHTML = `
      <div class="empty-state">
        <h3>UPCOMING SCHEDULE TO BE ANNOUNCED</h3>
        <p>Contact MSU Rugby Club for current practice and match information.</p>
        <a href="mailto:montclairmcrugby@gmail.com">EMAIL THE CLUB →</a>
      </div>`;
    return;
  }

  const isGame = nextEvent.type === "game";
  const homeAwayLabel = nextEvent.homeAway === "away" ? "AWAY" : "HOME";
  container.className = "match-card";
  container.innerHTML = `
    <div class="match-team">
      <span>${isGame ? homeAwayLabel + " CLUB" : "HOME CLUB"}</span>
      <h3>MSU RUGBY</h3>
      <span>MONTCLAIR STATE</span>
    </div>
    <div class="match-vs">
      <strong>${isGame ? "VS" : "TRAINING"}</strong>
      <span>${formatDate(nextEvent.date)}</span>
      <span>${nextEvent.time || "TIME TBA"}</span>
    </div>
    <div class="match-team">
      <span>${isGame ? "OPPONENT" : "SESSION"}</span>
      <h3>${nextEvent.opponent || (isGame ? "OPPONENT TBA" : "TEAM PRACTICE")}</h3>
      <span>${nextEvent.location || "LOCATION TBA"}</span>
    </div>`;
}

function statusLabel(status) {
  if (status === "cancelled") return "CANCELLED";
  if (status === "postponed") return "POSTPONED";
  return null;
}

function renderSchedule(filter = currentScheduleFilter) {
  currentScheduleFilter = filter;
  const container = document.getElementById("scheduleList");
  if (!container) return;

  const events = schedule
    .filter(event => filter === "all" || event.type === filter)
    .sort(compareEvents);

  if (events.length === 0) {
    const label = filter === "all" ? "EVENTS" : `${filter.toUpperCase()}S`;
    container.innerHTML = `
      <div class="empty-state">
        <h3>NO ${label} POSTED YET</h3>
        <p>Confirmed matches and practices will be added here. Contact the club for the latest information.</p>
        <a href="mailto:montclairmcrugby@gmail.com">montclairmcrugby@gmail.com</a>
      </div>`;
    return;
  }

  container.innerHTML = events.map(event => {
    const specialStatus = statusLabel(event.status);
    const label = event.type === "game" ? "MATCH" : "PRACTICE";
    const homeAway =
      event.type === "game"
        ? (event.homeAway === "away" ? "Away" : "Home")
        : "";
    const title = event.type === "game"
      ? `${homeAway}: vs ${event.opponent || "Opponent TBA"}`
      : (event.opponent || "Team Practice");
    const detail = specialStatus || event.time || "TIME TBA";
    return `
      <div class="schedule-row">
        <div class="schedule-date">${formatDate(event.date)}<span>${label}</span></div>
        <div class="schedule-opponent">
          <h3>${title}</h3>
          <span>${event.location || "Location TBA"}</span>
        </div>
        <div class="schedule-location">${event.time || ""}</div>
        <div class="schedule-result ${specialStatus ? "schedule-cancelled" : ""}">${detail}</div>
      </div>`;
  }).join("");
}

function setupScheduleFilters() {
  const buttons = document.querySelectorAll(".schedule-filter");
  buttons.forEach(button => {
    button.addEventListener("click", () => {
      buttons.forEach(item => item.classList.remove("active"));
      button.classList.add("active");
      renderSchedule(button.dataset.filter || "all");
    });
  });
}

async function loadSchedule() {
  try {
    const response = await fetch("/api/events");
    if (!response.ok) throw new Error("Failed to load schedule");
    const data = await response.json();
    schedule = (data.events || []).map(mapApiEvent);
  } catch (error) {
    schedule = [];
  }
  renderNextMatch();
  renderSchedule();
}

function renderStaff(staff) {
  const container = document.getElementById("staffList");
  if (!container) return;

  const roles = [
    { key: "PresidentName", imageKey: "PresidentImage", label: "CLUB PRESIDENT" },
    { key: "CoachName", imageKey: "CoachImage", label: "HEAD COACH" },
    { key: "CaptainName", imageKey: "CaptainImage", label: "TEAM CAPTAIN" }
  ];

  container.innerHTML = roles.map(role => {
    const name = (staff?.[role.key] || "").trim();
    const imageUrl = (staff?.[role.imageKey] || "").trim();
    const photo = imageUrl
      ? `<div class="coach-photo"><img src="${imageUrl}" alt="${name || role.label}" width="200" height="200"></div>`
      : `<div class="coach-photo">MSU</div>`;
    return `
      <div class="col-md-4">
        <div class="coach-card">
          ${photo}
          <div>
            <span>${role.label}</span>
            <h3>${name || "TO BE ANNOUNCED"}</h3>
            <p>${name ? "Managed from the club admin panel." : "Leadership details will appear here once added."}</p>
          </div>
        </div>
      </div>`;
  }).join("");
}

async function loadStaff() {
  try {
    const response = await fetch("/api/staff");
    if (!response.ok) throw new Error("Failed to load staff");
    renderStaff(await response.json());
  } catch (error) {
    renderStaff({});
  }
}

function renderSeasonRecordBand(container, kicker, title, wins, losses) {
  if (!container) return;
  container.innerHTML = `
    <div class="season-record-copy">
      <span class="section-kicker">${kicker}</span>
      <h3>${title}</h3>
    </div>
    <div class="season-record-score">
      <strong>${wins} - ${losses}</strong>
      <span>WINS · LOSSES</span>
    </div>`;
}

async function loadSeasonRecords() {
  const currentBox = document.getElementById("currentSeasonRecord");
  const historyBox = document.getElementById("allTimeRecord");

  try {
    const response = await fetch("/api/season-records");
    if (!response.ok) throw new Error("Failed to load season records");
    const data = await response.json();
    const current = data.currentRecord || { SeasonLabel: data.currentSeason || "", Wins: 0, Losses: 0 };
    const allTime = data.allTime || { Wins: 0, Losses: 0 };

    renderSeasonRecordBand(
      currentBox,
      "CURRENT SEASON",
      `${current.SeasonLabel || "SEASON"} RECORD`,
      current.Wins || 0,
      current.Losses || 0
    );
    renderSeasonRecordBand(
      historyBox,
      "ALL-TIME",
      "CLUB RECORD",
      allTime.Wins || 0,
      allTime.Losses || 0
    );
  } catch (error) {
    renderSeasonRecordBand(currentBox, "CURRENT SEASON", "SEASON RECORD", 0, 0);
    renderSeasonRecordBand(historyBox, "ALL-TIME", "CLUB RECORD", 0, 0);
  }
}

function setupMessageCounter() {
  const message = document.getElementById("message");
  const counter = document.getElementById("messageCount");
  const warning = document.getElementById("messageLimitWarning");
  if (!message || !counter) return;

  const maxLength = 300;

  const updateCounter = () => {
    const length = message.value.length;
    counter.textContent = `${length} / ${maxLength}`;

    if (warning) {
      if (length >= maxLength) {
        warning.classList.remove("d-none");
      } else {
        warning.classList.add("d-none");
      }
    }
  };

  message.addEventListener("input", updateCounter);
  updateCounter();
}

function setupJoinForm() {
  const form = document.getElementById("joinForm");
  const confirmation = document.getElementById("joinConfirmation");
  const errorBox = document.getElementById("joinError");
  if (!form) return;

  form.addEventListener("submit", async event => {
    event.preventDefault();

    const name = document.getElementById("playerName")?.value.trim() || "";
    const email = document.getElementById("playerEmail")?.value.trim() || "";
    const position = document.getElementById("position")?.value || "";
    const experience = document.getElementById("experience")?.value || "";
    const message = document.getElementById("message")?.value.trim() || "";
    const submitButton = form.querySelector("button[type='submit']");
    const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content;

    if (confirmation) confirmation.classList.add("d-none");
    if (errorBox) errorBox.classList.add("d-none");
    if (submitButton) submitButton.disabled = true;

    try {
      const headers = { "Content-Type": "application/json" };
      if (csrfToken) {
        headers["X-CSRF-Token"] = csrfToken;
      }

      const response = await fetch("/api/recruitment", {
        method: "POST",
        credentials: "same-origin",
        headers,
        body: JSON.stringify({
          FullName: name,
          Email: email,
          Position: position,
          ExperienceLevel: experience,
          Comments: message
        })
      });

      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(data.error || "Something went wrong. Please try again.");
      }

      if (confirmation) {
        confirmation.classList.remove("d-none");
        confirmation.textContent =
          "Submitted! Your email app should open with your message. Press send in your email app to complete your inquiry.";
      }

      const subject = encodeURIComponent("MSU Rugby Club - New Player Interest");
      const body = encodeURIComponent(
        `Name: ${name}\nEmail: ${email}\nPosition interest: ${position}\nExperience: ${experience}\n\nMessage:\n${message}`
      );

      window.location.href =
        `mailto:montclairmcrugby@gmail.com?subject=${subject}&body=${body}`;

        clearJoinForm();
    } catch (error) {
      if (errorBox) {
        errorBox.textContent =
          error instanceof TypeError
            ? "Could not reach the server. Please try again later."
            : error.message;
        errorBox.classList.remove("d-none");
      }
    } finally {
      if (submitButton) submitButton.disabled = false;
    }
  });
}

function clearJoinForm() {
  const form = document.getElementById("joinForm");
  if (!form) return;
  form.reset(); // clears name, email, position, experience, message

  // Reset the character counter and warning
  const counter = document.getElementById("messageCount");
  const warning = document.getElementById("messageLimitWarning");
  if (counter) counter.textContent = "0 / 300";
  if (warning) warning.classList.add("d-none");
}


async function loadSiteContent() {
  const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[c]));

  const safeHttpsUrl = value => {
    if (!value) return "";
    try {
      const url = new URL(String(value).trim(), window.location.origin);
      if (url.protocol !== "https:" && !(url.protocol === "http:" && url.origin === window.location.origin)) return "";
      return url.href;
    } catch {
      return "";
    }
  };

  const loadJson = async path => {
    const response = await fetch(path, {
      method: "GET",
      credentials: "same-origin",
      cache: "no-store",
      headers: { Accept: "application/json" }
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(data.error || `Request failed (${response.status})`);
    }
    return data;
  };

  const [staffResult, alumniResult, newsResult, settingsResult] = await Promise.allSettled([
    loadJson("/api/staff-profiles"),
    loadJson("/api/alumni"),
    loadJson("/api/news"),
    loadJson("/api/site-settings")
  ]);

  const card = profile => {
    const imageUrl = safeHttpsUrl(profile.ImageURL);
    return `<div class="col-md-4"><div class="coach-card">${imageUrl
      ? `<div class="coach-photo"><img src="${escapeHtml(imageUrl)}" alt="${escapeHtml(profile.Name)}" width="200" height="200" loading="lazy"></div>`
      : `<div class="coach-photo">MSU</div>`
    }<div><span>${escapeHtml((profile.Role || "player").toUpperCase())}</span><h3>${escapeHtml(profile.Name)}</h3><p>${escapeHtml(profile.Position || "")}</p>${profile.Email
      ? `<a href="mailto:${escapeHtml(profile.Email)}">Contact</a>` : ""
    }</div></div></div>`;
  };

  const staff = document.getElementById("staffList");
  const roster = document.getElementById("rosterList");
  if (staffResult.status === "fulfilled") {
    const profiles = staffResult.value.profiles || [];
    if (staff) {
      staff.innerHTML = profiles
        .filter(profile => ["president", "coach", "captain"].includes(profile.Role))
        .map(card).join("") || "<p class='text-muted'>Leadership profiles will appear here.</p>";
    }
    if (roster) {
      roster.innerHTML = profiles
        .filter(profile => profile.Role === "player")
        .map(card).join("") || "<p class='text-muted'>Player profiles will appear here.</p>";
    }
  } else {
    console.error("Unable to load staff profiles:", staffResult.reason);
    if (staff) staff.innerHTML = "<p class='text-muted'>Leadership profiles are temporarily unavailable.</p>";
    if (roster) roster.innerHTML = "<p class='text-muted'>Player profiles are temporarily unavailable.</p>";
  }

  const alumni = document.getElementById("alumniList");
  if (alumniResult.status === "fulfilled" && alumni) {
    alumni.innerHTML = (alumniResult.value.alumni || []).map(profile => {
      const imageUrl = safeHttpsUrl(profile.ImageURL);
      return `<div class="col-md-4"><div class="coach-card">${imageUrl
        ? `<div class="coach-photo"><img src="${escapeHtml(imageUrl)}" alt="${escapeHtml(profile.Name)}" width="200" height="200" loading="lazy"></div>` : ""
      }<div><h3>${escapeHtml(profile.Name)}</h3><span>${escapeHtml(profile.GraduationYear)} ${escapeHtml(profile.Position)}</span><p>${escapeHtml(profile.Bio)}</p></div></div></div>`;
    }).join("") || "<p class='text-muted'>Alumni profiles will appear here.</p>";
  } else if (alumni) {
    console.error("Unable to load alumni profiles:", alumniResult.reason);
    alumni.innerHTML = "<p class='text-muted'>Alumni profiles are temporarily unavailable.</p>";
  }

  // Show the number of players / alumni on the fold-out buttons
  if (staffResult.status === "fulfilled") {
    setToggleCount("rosterCollapse", (staffResult.value.profiles || []).filter(p => p.Role === "player").length);
  }
  if (alumniResult.status === "fulfilled") {
    setToggleCount("alumniCollapse", (alumniResult.value.alumni || []).length);
  }

  const news = document.getElementById("newsList");
  if (newsResult.status === "fulfilled" && news) {
    news.innerHTML = (newsResult.value.articles || []).map((article, index) => {
      const imageUrl = safeHttpsUrl(article.ImageURL);
      const dateLabel = article.CreatedAt
        ? new Date(article.CreatedAt).toLocaleDateString()
        : "CLUB NEWS";
      const summary = article.Summary || "";
      const body = article.Body || "";
      const bodyId = `newsBody${index}`;

      let textHtml = "";
      if (summary) {
        textHtml += `<p>${escapeHtml(summary)}</p>`;
      }
      if (body && summary) {
        textHtml += `<div class="collapse" id="${bodyId}"><p style="white-space: pre-line;">${escapeHtml(body)}</p></div>
          <a class="news-read-more" data-bs-toggle="collapse" href="#${bodyId}" role="button" aria-expanded="false" aria-controls="${bodyId}">Read more</a>`;
      } else if (body) {
        textHtml += `<p style="white-space: pre-line;">${escapeHtml(body)}</p>`;
      }

      return `<div class="col-md-6"><article class="featured-news">${imageUrl
        ? `<img class="news-image" src="${escapeHtml(imageUrl)}" alt="${escapeHtml(article.Title)}" loading="lazy">` : ""
      }<div class="news-content"><span class="news-date">${escapeHtml(dateLabel)}</span><h3>${escapeHtml(article.Title)}</h3>${textHtml}</div></article></div>`;
    }).join("") || "<p class='text-muted'>No news articles have been posted yet.</p>";

    news.querySelectorAll(".news-read-more").forEach(link => {
      const target = document.querySelector(link.getAttribute("href"));
      if (!target) return;
      target.addEventListener("show.bs.collapse", () => { link.textContent = "Show less"; });
      target.addEventListener("hide.bs.collapse", () => { link.textContent = "Read more"; });
    });
  } else if (news) {
    console.error("Unable to load news:", newsResult.reason);
    news.innerHTML = "<p class='text-muted'>News is temporarily unavailable.</p>";
  }

  if (settingsResult.status === "fulfilled") {
    const settings = settingsResult.value;
    const logo = document.getElementById("siteLogo");
    const logoUrl = safeHttpsUrl(settings.logo_url);
    if (logo && logoUrl) {
      logo.innerHTML = `<img src="${escapeHtml(logoUrl)}" alt="MSU Rugby logo" style="max-height:64px;max-width:100%;object-fit:contain">`;
    }
    const instagram = document.getElementById("instagramLink");
    const instagramUrl = safeHttpsUrl(settings.instagram_url);
    if (instagram && instagramUrl) instagram.href = instagramUrl;

    const heroImage = document.getElementById("heroImage");
    const heroImageUrl = safeHttpsUrl(settings.hero_image_url);
    if (heroImage && heroImageUrl) {
      heroImage.style.backgroundImage = `url("${heroImageUrl}")`;
      heroImage.style.backgroundSize = "cover";
      heroImage.style.backgroundPosition = "center";
    }

    const aboutImage = document.getElementById("aboutImage");
    const aboutImageUrl = safeHttpsUrl(settings.about_image_url);
    if (aboutImage && aboutImageUrl) {
      aboutImage.textContent = "";
      aboutImage.style.backgroundImage = `url("${aboutImageUrl}")`;
      aboutImage.style.backgroundSize = "cover";
      aboutImage.style.backgroundPosition = "center";
      aboutImage.setAttribute("role", "img");
      aboutImage.setAttribute("aria-label", "Montclair State Rugby team");
    }
  } else {
    console.error("Unable to load site settings:", settingsResult.reason);
  }
}

function refreshToggle(button, expanded) {
  const target = document.querySelector(button.dataset.bsTarget);
  if (expanded === undefined) {
    expanded = !!target && target.classList.contains("show");
  }
  const count = button.dataset.count ? ` (${button.dataset.count})` : "";
  button.textContent = `${expanded ? "HIDE" : "SHOW"} ${button.dataset.label || ""}${count}`;
}

function setToggleCount(targetId, count) {
  const button = document.querySelector(`.section-toggle[data-bs-target="#${targetId}"]`);
  if (!button) return;
  button.dataset.count = count;
  refreshToggle(button);
}

function setupCollapsibleSections() {
  document.querySelectorAll(".section-toggle").forEach(button => {
    const target = document.querySelector(button.dataset.bsTarget);
    if (!target) return;
    target.addEventListener("show.bs.collapse", () => refreshToggle(button, true));
    target.addEventListener("hide.bs.collapse", () => refreshToggle(button, false));
    refreshToggle(button);
  });

  // Open the section automatically when someone jumps to it from the nav menu
  const sectionTargets = { "#roster": "rosterCollapse", "#alumni": "alumniCollapse" };
  const openFromHash = () => {
    const id = sectionTargets[window.location.hash];
    const target = id && document.getElementById(id);
    if (target && window.bootstrap) {
      bootstrap.Collapse.getOrCreateInstance(target, { toggle: false }).show();
    }
  };
  window.addEventListener("hashchange", openFromHash);
  openFromHash();
}

function setCurrentYear() {
  const year = document.getElementById("currentYear");
  if (year) year.textContent = new Date().getFullYear();
}

document.addEventListener("DOMContentLoaded", () => {
  setupScheduleFilters();
  setupMessageCounter();
  setupJoinForm();
  setupCollapsibleSections();
  setCurrentYear();
  loadSchedule();
  loadSeasonRecords();
  loadSiteContent();
});