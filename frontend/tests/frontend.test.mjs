import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND_DIR = path.resolve(__dirname, '..');

test('App.jsx defines all 8 required routes', () => {
  const appSource = fs.readFileSync(path.join(FRONTEND_DIR, 'src/App.jsx'), 'utf8');
  for (const route of ['workspace', 'workflow', 'tools', 'history', 'memory', 'analytics', 'settings']) {
    assert.ok(appSource.includes(`path="${route}"`), `Missing route: ${route}`);
  }
  assert.ok(appSource.includes('<Route index element={<DashboardPage />} />'));
});

test('Design tokens preserve Section 9 editorial palette', () => {
  const css = fs.readFileSync(path.join(FRONTEND_DIR, 'src/styles/index.css'), 'utf8');
  for (const hex of ['#111111', '#191919', '#202020', '#FF805C', '#FFAA80', '#F5F3EF', '#A6A29D', '#343434', '#79C99E']) {
    assert.ok(css.includes(hex), `Missing palette token: ${hex}`);
  }
});

test('Layout includes skip-to-content link and primary navigation landmark', () => {
  const layout = fs.readFileSync(path.join(FRONTEND_DIR, 'src/components/Layout.jsx'), 'utf8');
  assert.ok(layout.includes('href="#main-content"'));
  assert.ok(layout.includes('id="main-content"'));
  assert.ok(layout.includes('aria-label="Primary navigation"'));
});

test('Frontend api.js never references secret backend env keys', () => {
  const apiSource = fs.readFileSync(path.join(FRONTEND_DIR, 'src/services/api.js'), 'utf8');
  assert.ok(!apiSource.includes('GEMINI_API_KEY'));
  assert.ok(!apiSource.includes('GITHUB_TOKEN'));
  assert.ok(!apiSource.includes('GOOGLE_CLIENT_SECRET'));
});

test('CSS enforces high-visibility keyboard focus outlines', () => {
  const css = fs.readFileSync(path.join(FRONTEND_DIR, 'src/styles/index.css'), 'utf8');
  assert.ok(css.includes(':focus-visible'));
  assert.ok(css.includes('#FF805C'));
});

test('Interactive inputs and controls include accessible labels', () => {
  const history = fs.readFileSync(path.join(FRONTEND_DIR, 'src/pages/HistoryPage.jsx'), 'utf8');
  const memory = fs.readFileSync(path.join(FRONTEND_DIR, 'src/pages/MemoryPage.jsx'), 'utf8');
  const settings = fs.readFileSync(path.join(FRONTEND_DIR, 'src/pages/SettingsPage.jsx'), 'utf8');
  assert.ok(history.includes('aria-label="Search task history"'));
  assert.ok(history.includes('aria-label="Filter tasks by status"'));
  assert.ok(memory.includes('aria-pressed={category === item.value}'));
  assert.ok(settings.includes('htmlFor="settings-require-approval"'));
});

test('HTML includes meta description and Workflow marks current step', () => {
  const html = fs.readFileSync(path.join(FRONTEND_DIR, 'index.html'), 'utf8');
  const workflow = fs.readFileSync(path.join(FRONTEND_DIR, 'src/pages/WorkflowPage.jsx'), 'utf8');
  assert.ok(html.includes('name="description"'));
  assert.ok(workflow.includes("aria-current={isCurrent ? 'step' : undefined}"));
});

test('CSS supports prefers-reduced-motion accessibility', () => {
  const css = fs.readFileSync(path.join(FRONTEND_DIR, 'src/styles/index.css'), 'utf8');
  assert.ok(css.includes('prefers-reduced-motion: reduce'));
});

test('Error banners across pages use role="alert"', () => {
  for (const page of ['WorkspacePage.jsx', 'ToolsPage.jsx', 'MemoryPage.jsx', 'HistoryPage.jsx', 'SettingsPage.jsx']) {
    const src = fs.readFileSync(path.join(FRONTEND_DIR, 'src/pages', page), 'utf8');
    assert.ok(src.includes('role="alert"'), `${page} missing role="alert"`);
  }
});

test('Data-fetching pages include aria-busy loading states', () => {
  for (const page of ['DashboardPage.jsx', 'HistoryPage.jsx', 'MemoryPage.jsx', 'ToolsPage.jsx']) {
    const src = fs.readFileSync(path.join(FRONTEND_DIR, 'src/pages', page), 'utf8');
    assert.ok(src.includes('aria-busy'), `${page} missing aria-busy`);
  }
});

test('Workflow pipeline uses semantic ordered list', () => {
  const workflow = fs.readFileSync(path.join(FRONTEND_DIR, 'src/pages/WorkflowPage.jsx'), 'utf8');
  assert.ok(workflow.includes('<ol'));
  assert.ok(workflow.includes('<li'));
});

test('Deployment configs define security headers', () => {
  const rootDir = path.resolve(FRONTEND_DIR, '..');
  const vercel = fs.readFileSync(path.join(rootDir, 'vercel.json'), 'utf8');
  const netlify = fs.readFileSync(path.join(rootDir, 'netlify.toml'), 'utf8');
  for (const header of ['X-Content-Type-Options', 'X-Frame-Options', 'Referrer-Policy', 'Permissions-Policy']) {
    assert.ok(vercel.includes(header), `vercel.json missing ${header}`);
    assert.ok(netlify.includes(header), `netlify.toml missing ${header}`);
  }
});
