'use strict';
const list = document.querySelector('#repositories');
const notice = document.querySelector('#notice');
const filter = document.querySelector('#filter');
const refresh = document.querySelector('#refresh');
const measureSize = document.querySelector('#measure-size');
const registrySize = document.querySelector('#registry-size');
const maintenance = document.querySelector('#maintenance');
const settings = document.querySelector('#settings');
const gcForm = document.querySelector('#gc-form');
const gcFields = document.querySelector('#gc-fields');
const gcEnabled = document.querySelector('#gc-enabled');
const gcTime = document.querySelector('#gc-time');
const gcTimezone = document.querySelector('#gc-timezone');
const gcStatus = document.querySelector('#gc-status');
const deleteResult = document.querySelector('#delete-result');
let gcTimer;
let inventory = null;
// The server holds the session; the browser only has an HttpOnly cookie this
// script cannot read. The password is sent once, to sign in, and never stored.
let session = null; // { username, role } from /api/session
const signin = document.querySelector('#signin');
const app = document.querySelector('#app');
const signout = document.querySelector('#signout');
const signinForm = document.querySelector('#signin-form');
const signinError = document.querySelector('#signin-error');
const signinSubmit = document.querySelector('#signin-submit');

function formatted(value, timeZone) {
  if (!value) return 'Unavailable';
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return 'Unavailable';
  try {
    return new Intl.DateTimeFormat(undefined, { year:'numeric', month:'short', day:'numeric', hour:'2-digit', minute:'2-digit', timeZone }).format(parsed);
  } catch { return parsed.toISOString(); }
}
function el(name, className, value) {
  const item = document.createElement(name);
  if (className) item.className = className;
  if (value !== undefined) item.textContent = value;
  return item;
}
// Every API call sends the session cookie (same origin only). State-changing
// calls add X-Registreasy-Action, which a cross-site page cannot send.
function api(path, method, action, body) {
  const headers = {};
  if (action) headers['X-Registreasy-Action'] = action;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  return fetch(path, {
    method: method || 'GET', cache: 'no-store', credentials: 'same-origin', headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}
const EXPIRED = 'Your session has expired. Please sign in again.';
async function callDelete(body) {
  const response = await api('/api/delete', 'POST', 'delete', body);
  const payload = await response.json().catch(() => ({}));
  if (response.status === 401) { showSignin(EXPIRED); throw Error('signed out'); }
  if (!response.ok || typeof payload.preview !== 'boolean') {
    const error = Error(payload.message || payload.error || ('Delete request returned HTTP ' + response.status));
    error.definite = response.status < 500 && !response.ok;
    throw error;
  }
  return payload;
}
function showNotice(message, isError) {
  notice.textContent = message;
  notice.classList.toggle('error', !!isError);
  notice.classList.remove('hidden');
}
function describe(plan) {
  const target = plan.scope === 'repository' ? plan.repository : plan.repository + ':' + plan.tag;
  return 'Delete from ' + target + '?\n\nTags affected: ' + plan.tags.join(', ')
    + '\nConfirm pushes to this repository are paused. Resume after the delete finishes.';
}
function showDeleteResult(message, detail, isError) {
  deleteResult.replaceChildren(el('strong', '', message));
  if (detail.length) {
    const items = el('ul');
    for (const entry of detail) items.append(el('li', '', entry.status + ' · ' + entry.digest));
    deleteResult.append(items);
  }
  deleteResult.classList.toggle('error', isError);
  deleteResult.classList.remove('hidden');
}
async function deleteFlow(repo, tag) {
  deleteResult.classList.add('hidden');
  if (!window.confirm('Pause pushes to ' + repo + ' before previewing. Continue once publishers have finished pushing.')) return;
  let confirming = false;
  try {
    const body = tag ? { repo, tag } : { repo };
    const plan = await callDelete({ ...body, preview: true });
    if (!window.confirm(describe(plan))) return;
    confirming = true;
    const done = await callDelete({ ...body, plan_id: plan.plan_id });
    const target = tag ? repo + ':' + tag : repo;
    const message = {
      confirmed: 'Deleted ' + target + '.',
      partial: 'Partially deleted ' + target + '. Review the result before retrying.',
      unknown: 'Delete outcome unknown for ' + target + '. Preview again before retrying.',
      refused: 'The registry refused the delete for ' + target + '.',
    };
    showDeleteResult(message[done.outcome], done.outcomes, !done.deleted);
    await load();
  } catch (error) {
    if (!session) return;
    if (confirming && !error.definite) {
      showDeleteResult('Delete outcome unknown. Preview again before retrying.', [], true);
    } else {
      showDeleteResult(error.message, [], true);
    }
  }
}
async function loadMaintenance(action, body) {
  const currentSession = session;
  gcFields.disabled = true;
  try {
    const response = await api('/api/maintenance', action ? 'POST' : 'GET', action, body);
    if (session !== currentSession || !maintenance.open) return;
    if (response.status === 401) return showSignin(EXPIRED);
    const state = await response.json();
    if (!response.ok) {
      const error = Error(state.message || 'Garbage collection status unavailable.');
      error.definite = response.status < 500;
      throw error;
    }
    gcEnabled.checked = state.enabled;
    gcTime.value = state.time;
    gcTimezone.value = state.timezone;
    const next = state.next_run ? 'Next window: ' + formatted(state.next_run, state.timezone) + '.' : 'Schedule disabled.';
    const last = state.last_run;
    gcStatus.textContent = [
      state.active ? 'Maintenance requested. Registry access will be interrupted.' : next,
      'Time zone: ' + state.timezone + '.',
      state.cleanup_pending ? 'Cleanup pending.' : '',
      last ? 'Last run ' + last.outcome + ' on ' + formatted(last.finished_at, state.timezone) + '.' : '',
    ].filter(Boolean).join(' ');
    if (state.active) {
      gcTimer = setTimeout(watchMaintenance, 2000);
      return;
    }
    if (action === 'gc-settings') gcStatus.textContent = 'Schedule saved. ' + gcStatus.textContent;
    gcFields.disabled = false;
    return !state.active;
  } catch (error) {
    if (session !== currentSession || !maintenance.open) return;
    gcStatus.textContent = error.message;
    if (action === 'gc-run' && !error.definite) {
      gcStatus.textContent = 'Checking whether maintenance started…';
      gcTimer = setTimeout(watchMaintenance, 2000);
    } else {
      gcFields.disabled = false;
    }
  }
}
async function watchMaintenance() {
  if (!session?.can_delete || !maintenance.open) return;
  const ready = await loadMaintenance();
  if (ready) await load();
  else if (!gcFields.disabled) {
    gcFields.disabled = true;
    gcStatus.textContent = 'Waiting for the registry to return…';
    gcTimer = setTimeout(watchMaintenance, 2000);
  }
}
const zones = ['UTC', ...(Intl.supportedValuesOf ? Intl.supportedValuesOf('timeZone') : [])];
document.querySelector('#timezones').replaceChildren(...zones.map(zone => {
  const option = document.createElement('option');
  option.value = zone;
  return option;
}));
settings.addEventListener('click', () => {
  maintenance.showModal();
  gcStatus.textContent = 'Loading settings…';
  loadMaintenance();
});
document.querySelector('#settings-close').addEventListener('click', () => maintenance.close());
maintenance.addEventListener('close', () => clearTimeout(gcTimer));
gcForm.addEventListener('submit', event => {
  event.preventDefault();
  loadMaintenance('gc-settings', { enabled: gcEnabled.checked, time: gcTime.value, timezone: gcTimezone.value.trim() });
});
document.querySelector('#gc-run').addEventListener('click', () => {
  if (window.confirm('Run garbage collection now? Pushes and pulls will be interrupted.')) {
    loadMaintenance('gc-run', {});
  }
});
function button(label, className, onClick) {
  const b = el('button', className, label);
  b.type = 'button';
  b.addEventListener('click', onClick);
  return b;
}
function imageGroups(tags) {
  const groups = [];
  const byDigest = new Map();
  for (const tag of tags) {
    let group = tag.digest && byDigest.get(tag.digest);
    if (!group) {
      group = [];
      groups.push(group);
      if (tag.digest) byDigest.set(tag.digest, group);
    }
    group.push(tag);
  }
  return groups;
}
function sizeLabel(bytes) {
  if (!Number.isSafeInteger(bytes) || bytes < 0) return 'Unavailable';
  if (bytes < 1024) return bytes + ' B';
  const units = ['KiB', 'MiB', 'GiB', 'TiB'];
  let unit = -1;
  do { bytes /= 1024; unit++; } while (bytes >= 1024 && unit < units.length - 1);
  return bytes.toFixed(1) + ' ' + units[unit];
}
function render() {
  list.replaceChildren();
  if (!inventory) return;
  const search = filter.value.trim().toLowerCase();
  const canDelete = inventory.can_delete === true;
  let shown = 0;
  for (const repo of inventory.repositories) {
    const match = repo.name.toLowerCase().includes(search);
    const groups = imageGroups(repo.tags).filter(group => match || group.some(tag => tag.tag.toLowerCase().includes(search)));
    if (!match && !groups.length) continue;
    const tags = groups.flat();
    shown++;
    const card = el('article', 'repo');
    const head = el('div','repo-head');
    const actions = el('div','repo-actions');
    actions.append(el('div','repo-meta',tags.length + (tags.length === 1 ? ' tag':' tags')));
    if (canDelete && repo.tags.length) actions.append(button('Delete all tags', 'danger', () => deleteFlow(repo.name, null)));
    head.append(el('div','repo-title',repo.name), actions);
    card.append(head);
    if (tags.length) {
      const wrapper = el('div','table-wrap');
      const table = el('table');
      const thead = el('thead');
      const titles = el('tr');
      for (const title of ['Tag','Version','Tag updated¹','Image built²','Size³','Platforms','Digest']) titles.append(el('th','',title));
      if (canDelete) titles.append(el('th','actions',''));
      thead.append(titles); table.append(thead);
      const tbody = el('tbody');
      for (const group of groups) {
        const tag = group[0];
        const row = el('tr');
        const tagCell = el('td');
        const versionCell = el('td');
        for (const item of group) {
          const isVersion = /^rev-[a-f0-9]{7,}/i.test(item.tag);
          const tagLabel = el('span', isVersion ? 'tag-sha' : 'tag', item.tag);
          tagLabel.title = item.tag;
          (isVersion ? versionCell : tagCell).append(tagLabel);
        }
        row.append(tagCell, versionCell);
        row.append(el('td',tag.tag_updated_at?'':'missing',formatted(tag.tag_updated_at)));
        row.append(el('td',tag.built_at?'':'missing',formatted(tag.built_at)));
        const size = el('td', tag.size_bytes == null ? 'missing' : '', sizeLabel(tag.size_bytes));
        if (tag.platform) size.append(el('small', 'platform', 'For ' + tag.platform));
        row.append(size);
        row.append(el('td', tag.platforms?.length ? '' : 'missing', tag.platforms?.join(', ') || 'Unavailable'));
        const digestCell = el('td');
        const digest = el('code','',tag.digest ? tag.digest.slice(0,23) + '…' : 'Unavailable');
        if (tag.digest) digest.title = tag.digest;
        digestCell.append(digest); row.append(digestCell);
        if (canDelete) {
          const cell = el('td','actions');
          cell.append(button('Delete', 'danger small', () => deleteFlow(repo.name, tag.tag)));
          row.append(cell);
        }
        tbody.append(row);
      }
      table.append(tbody);wrapper.append(table);card.append(wrapper);
    } else card.append(el('div','no-tags', repo.error ? 'Tags could not be read' : 'No tags found'));
    const foot=el('div','repo-foot');
    foot.append(el('span','', 'Last tagged: '+formatted(repo.updated_at)),el('span','', canDelete ? 'Publisher access' : 'Read-only'));
    card.append(foot);list.append(card);
  }
  notice.classList.toggle('hidden', shown > 0);
  if (!shown) notice.textContent = search ? 'No matching repositories or tags.' : 'No images have been pushed yet.';
}
async function getHealth() {
  const dot = document.querySelector('#status-dot');
  const label = document.querySelector('#status-text');
  try {
    const response = await fetch('/healthz',{cache:'no-store'});
    const state = await response.json();
    const healthy = response.ok && state.status === 'ok';
    dot.className = 'dot '+(healthy?'ok':'bad');
    label.textContent = healthy ? 'Registry healthy' : 'Registry degraded';
  } catch { dot.className='dot bad'; label.textContent='Health unavailable'; }
}
function applyInventory() {
  document.querySelector('#repo-count').textContent=inventory.repository_count;
  document.querySelector('#tag-count').textContent=inventory.tag_count;
  if (!measureSize.disabled && inventory.size_bytes != null) registrySize.textContent = sizeLabel(inventory.size_bytes);
  document.querySelector('#last-checked').textContent=formatted(inventory.generated_at);
  render();
}
async function load() {
  if (!session) return showSignin();
  refresh.disabled=true;
  showNotice('Loading inventory…', false);
  try {
    const response = await api('/api/inventory');
    if (response.status === 401) { showSignin(EXPIRED); return; }
    if (response.status === 429) throw Error('Too many requests; wait a few seconds and refresh.');
    if (!response.ok) {
      const state = await response.json().catch(() => ({}));
      if (state.error === 'inventory_limit') {
        throw Error('Inventory is limited to ' + state.limit.toLocaleString() + ' repositories or tags. Use Docker to access images.');
      }
      throw Error('Inventory unavailable (HTTP ' + response.status + ')');
    }
    inventory=await response.json();
    applyInventory();
  } catch(error) {
    inventory = null;
    list.replaceChildren();
    showNotice(error.message || 'Inventory unavailable', true);
  } finally { refresh.disabled=false; }
  await getHealth();
}
function resetSigninForm() {
  document.querySelector('#password').value = '';
  signinError.classList.add('hidden');
  const username = document.querySelector('#username');
  (username.value ? document.querySelector('#password') : username).focus();
}
function showSignin(message) {
  session = null;
  inventory = null;
  registrySize.textContent = '—';
  clearTimeout(gcTimer);
  if (maintenance.open) maintenance.close();
  deleteResult.classList.add('hidden');
  list.replaceChildren();
  app.classList.add('hidden');
  signout.classList.add('hidden');
  settings.classList.add('hidden');
  signin.classList.remove('hidden');
  resetSigninForm();
  if (message) { signinError.textContent = message; signinError.classList.remove('hidden'); }
}
function showApp() {
  signin.classList.add('hidden');
  app.classList.remove('hidden');
  signout.classList.remove('hidden');
  settings.classList.toggle('hidden', !session?.can_delete);
  document.querySelector('#app-sub').textContent = session && session.can_delete
    ? 'Publisher access: you can delete tagged images.'
    : 'Read-only access: browse and pull images.';
}
signinForm.addEventListener('submit', async event => {
  event.preventDefault();
  const pw = document.querySelector('#password').value;
  const user = document.querySelector('#username').value.trim();
  if (!pw || !user) return;
  signinSubmit.disabled = true;
  signinError.classList.add('hidden');
  try {
    const response = await api('/api/session', 'POST', 'signin', { username: user, password: pw });
    document.querySelector('#password').value = '';
    if (response.status === 401) {
      signinError.textContent = 'That username or password was not accepted.';
      signinError.classList.remove('hidden');
      document.querySelector('#password').focus();
      return;
    }
    if (response.status === 429) throw Error('too many attempts; wait a while and try again');
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw Error(payload.message || ('HTTP ' + response.status));
    session = payload;
    showApp();
    await load();
  } catch (error) {
    signinError.textContent = 'Sign-in failed: ' + error.message;
    signinError.classList.remove('hidden');
  } finally {
    signinSubmit.disabled = false;
  }
});
signout.addEventListener('click', async () => {
  try { await api('/api/session', 'DELETE', 'signout'); } catch { /* signed out locally regardless */ }
  showSignin();
});
filter.addEventListener('input',render);
refresh.addEventListener('click',load);
measureSize.addEventListener('click', async () => {
  const currentSession = session;
  measureSize.disabled = true;
  registrySize.textContent = 'Measuring…';
  try {
    const response = await api('/api/registry-size');
    if (session !== currentSession) return;
    if (response.status === 401) return showSignin(EXPIRED);
    if (response.status === 409) throw Error('Measurement in progress');
    if (!response.ok) throw Error('Unavailable');
    const { size_bytes } = await response.json();
    if (session === currentSession) registrySize.textContent = sizeLabel(size_bytes);
  } catch (error) {
    if (session === currentSession) registrySize.textContent = error.message;
  } finally {
    measureSize.disabled = false;
  }
});
// Resume an existing session (e.g. after a reload) without asking again.
async function start() {
  getHealth();
  try {
    const response = await api('/api/session');
    if (response.ok) { session = await response.json(); showApp(); await load(); return; }
  } catch { /* fall through to the sign-in form */ }
  showSignin();
}
start();
