const lookupForm = document.querySelector("#lookup-form");
const channelInput = document.querySelector("#channel-input");
const statusText = document.querySelector("#status");
const channelSummary = document.querySelector("#channel-summary");
const peersPanel = document.querySelector("#peers-panel");
const peerList = document.querySelector("#peer-list");
const results = document.querySelector("#results");
const analyzeButton = document.querySelector("#analyze-button");
let primaryChannel = null;

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}

function formatNumber(value) {
  return Number(value || 0).toLocaleString();
}

function setStatus(message, isError = false) {
  statusText.textContent = message;
  statusText.classList.toggle("error", isError);
}

async function requestJson(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "The request failed.");
  return data;
}

function renderChannel(channel) {
  channelSummary.innerHTML = `
    <div class="channel-card">
      ${channel.thumbnail ? `<img src="${escapeHtml(channel.thumbnail)}" alt="">` : ""}
      <div><h3>${escapeHtml(channel.title)}</h3>
      <p>${formatNumber(channel.subscriberCount)} subscribers · ${formatNumber(channel.videoCount)} videos</p></div>
    </div>`;
}

function renderPeers(peers) {
  peerList.innerHTML = peers.length ? peers.map((peer, index) => `
    <label class="peer">
      <input type="checkbox" value="${escapeHtml(peer.channelId)}" ${index < 5 ? "checked" : ""}>
      <span><strong>${escapeHtml(peer.title)}</strong> · ${peer.score}% match
        <p class="muted">${escapeHtml(peer.reasons.join(" · ") || "Suggested from YouTube channel search")}; ${formatNumber(peer.subscriberCount)} subscribers</p>
      </span>
    </label>`).join("") : `<p class="muted">No close matches found. Add channels by name, handle, or URL below.</p>`;
  peersPanel.classList.remove("hidden");
}

lookupForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  primaryChannel = null;
  peersPanel.classList.add("hidden");
  channelSummary.replaceChildren();
  results.replaceChildren();
  setStatus("Finding channel and matching peers…");
  try {
    primaryChannel = await requestJson(`/api/channel?channel=${encodeURIComponent(channelInput.value)}`);
    renderChannel(primaryChannel);
    const data = await requestJson(`/api/peers?channelId=${encodeURIComponent(primaryChannel.channelId)}`);
    renderPeers(data.peers);
    setStatus("Review the peer list, then start the analysis.");
  } catch (error) {
    setStatus(error.message, true);
  }
});

function renderInsights(insights) {
  const signals = insights.signals.length
    ? insights.signals.map((signal) => `
      <div class="signal"><b>${formatNumber(signal.count)}</b><span>${escapeHtml(signal.category)} · ${signal.sharePercent}%</span>
      ${signal.examples.length ? `<p class="examples">“${escapeHtml(signal.examples[0])}”</p>` : ""}</div>`).join("")
    : `<p class="muted">No comments were available to summarize.</p>`;
  const terms = insights.commonTerms.map((item) => `${escapeHtml(item.term)} (${formatNumber(item.count)})`).join(" · ");
  const themes = renderThemeList("Recurring themes", insights.themes);
  const requests = renderThemeList("Repeated audience requests", insights.requestThemes);
  const questions = renderThemeList("Repeated questions", insights.questionThemes);
  const concerns = renderThemeList("Repeated concerns", insights.concernThemes);
  return `<p class="muted">Pattern categories can overlap; examples are sampled comments, not verified conclusions.</p>
    <div class="signal-grid">${signals}</div>${themes}${requests}${questions}${concerns}
    ${terms ? `<p class="muted">Frequent terms: ${terms}</p>` : ""}`;
}

function renderThemeList(title, themes) {
  if (!themes.length) return "";
  return `<section class="theme-section"><h4>${escapeHtml(title)}</h4><ul class="theme-list">
    ${themes.map((item) => `<li><strong>${escapeHtml(item.theme)}</strong>
      <span>${formatNumber(item.commentCount)} comments · ${item.sharePercent}%</span>
      ${item.examples.length ? `<p class="examples">“${escapeHtml(item.examples[0])}”</p>` : ""}</li>`).join("")}
    </ul></section>`;
}

function renderResults(channels) {
  results.innerHTML = channels.map((result) => `
    <article class="result-card">
      <h2>${escapeHtml(result.channel.title)}</h2>
      <p class="summary-line">${formatNumber(result.commentInsights.commentCount)} comments sampled · ${formatNumber(result.videoCountScanned)} public videos scanned</p>
      ${renderInsights(result.commentInsights)}
      <h3>Selected videos</h3>
      ${result.videos.map((video) => `
        <div class="video">
          ${video.thumbnail ? `<img src="${escapeHtml(video.thumbnail)}" alt="">` : ""}
          <div><h3><a href="${escapeHtml(video.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(video.title)}</a></h3>
            <span class="badge">${video.selectedFor.map(escapeHtml).join(" + ")}</span>
            <p>${formatNumber(video.viewCount)} views · ${formatNumber(video.commentsFetched)} comments sampled</p>
            ${video.commentStatus ? `<p class="examples">${escapeHtml(video.commentStatus)}</p>` : ""}
            ${renderInsights(video.commentInsights)}
          </div>
        </div>`).join("")}
    </article>`).join("");
}

analyzeButton.addEventListener("click", async () => {
  if (!primaryChannel) return;
  const selectedIds = [...peerList.querySelectorAll('input[type="checkbox"]:checked')]
    .map((input) => input.value);
  if (selectedIds.length > 5) {
    setStatus("Select no more than five suggested peers.", true);
    return;
  }
  const manual = document.querySelector("#manual-peers").value
    .split(/\r?\n/).map((value) => value.trim()).filter(Boolean);
  if (selectedIds.length + manual.length > 5) {
    setStatus("Select or add no more than five peer channels in total.", true);
    return;
  }
  analyzeButton.disabled = true;
  results.replaceChildren();
  setStatus("Scanning channel video lists and sampling comments. This can take a few minutes…");
  try {
    const data = await requestJson("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ channelId: primaryChannel.channelId, peerIds: [...selectedIds, ...manual] }),
    });
    renderResults(data.channels);
    setStatus("Analysis complete. Check the sample counts and comment availability alongside each signal.");
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    analyzeButton.disabled = false;
  }
});
