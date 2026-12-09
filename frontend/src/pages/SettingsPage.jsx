import { useEffect, useState } from 'react';
import { Check, Save } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import { useHealth } from '../hooks/useHealth';
import { fetchSettings, fetchTools, updateSettings } from '../services/api';

export default function SettingsPage() {
  const { health } = useHealth();
  const [settings, setSettings] = useState(null);
  const [tools, setTools] = useState([]);
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    let active = true;
    Promise.all([fetchSettings(), fetchTools()])
      .then(([cfg, toolList]) => {
        if (active) {
          setSettings(cfg);
          setTools(toolList);
        }
      })
      .catch((err) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleSave(e) {
    e.preventDefault();
    if (!settings || saving) return;
    setSaving(true);
    setSavedNotice(false);
    setError(null);
    try {
      const updated = await updateSettings(settings);
      setSettings(updated);
      const refreshedTools = await fetchTools();
      setTools(refreshedTools);
      setSavedNotice(true);
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  function toggleToolEnabled(toolName) {
    setSettings((prev) => {
      const currentlyDisabled = Boolean(prev.disabled_tools?.[toolName]);
      return {
        ...prev,
        disabled_tools: {
          ...(prev.disabled_tools || {}),
          [toolName]: !currentlyDisabled,
        },
      };
    });
  }

  if (!settings) {
    return (
      <div>
        <PageHeader
          eyebrow="Governance"
          title="Settings & Permissions"
          description="Configure model defaults, human-in-the-loop approval gates, and tool execution policies."
        />
        <p className="text-sm text-[#A6A29D]">
          {error ? `Failed to load settings: ${error}` : 'Loading configuration...'}
        </p>
      </div>
    );
  }

  const integrations = health?.integrations || {};

  return (
    <form onSubmit={handleSave}>
      <PageHeader
        eyebrow="Governance"
        title="Settings & Permissions"
        description="Configure model defaults, human-in-the-loop approval gates, and tool execution policies."
        action={
          <button
            type="submit"
            disabled={saving}
            aria-live="polite"
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-md bg-[#FF805C] text-[#111111] text-sm font-medium hover:bg-[#FFAA80] disabled:opacity-50 transition-colors"
          >
            {savedNotice ? <Check size={15} aria-hidden="true" /> : <Save size={15} aria-hidden="true" />}
            {saving ? 'Saving...' : savedNotice ? 'Saved' : 'Save Settings'}
          </button>
        }
      />

      {error && <p role="alert" className="mb-4 text-sm text-[#FF805C]">{error}</p>}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className="bg-[#202020] border border-[#343434] rounded-lg p-6 space-y-4">
          <h3 className="text-sm font-medium text-[#F5F3EF]">AI Model Configuration</h3>

          <div className="grid grid-cols-2 gap-4">
            <div>
              <label htmlFor="settings-ai-provider" className="block text-xs text-[#A6A29D] mb-1.5">AI Provider</label>
              <select
                id="settings-ai-provider"
                value={settings.ai_provider || 'auto'}
                onChange={(e) =>
                  setSettings({ ...settings, ai_provider: e.target.value })
                }
                className="w-full px-3 py-2 rounded-md bg-[#191919] border border-[#343434] text-sm text-[#F5F3EF] focus:outline-none focus:border-[#FF805C]"
              >
                <option value="auto">Auto (Ollama local / Gemini)</option>
                <option value="gemini">Google Gemini</option>
                <option value="ollama">Local Ollama</option>
              </select>
            </div>
            <div>
              <label htmlFor="settings-ollama-model" className="block text-xs text-[#A6A29D] mb-1.5">Ollama Model</label>
              <input
                id="settings-ollama-model"
                type="text"
                value={settings.ollama_model || 'qwen3:4b'}
                onChange={(e) =>
                  setSettings({ ...settings, ollama_model: e.target.value })
                }
                className="w-full px-3 py-2 rounded-md bg-[#191919] border border-[#343434] text-sm text-[#F5F3EF] focus:outline-none focus:border-[#FF805C]"
              />
            </div>
          </div>

          <div>
            <label htmlFor="settings-gemini-model" className="block text-xs text-[#A6A29D] mb-1.5">Gemini Model</label>
            <select
              id="settings-gemini-model"
              value={settings.gemini_model}
              onChange={(e) =>
                setSettings({ ...settings, gemini_model: e.target.value })
              }
              className="w-full px-3 py-2 rounded-md bg-[#191919] border border-[#343434] text-sm text-[#F5F3EF] focus:outline-none focus:border-[#FF805C]"
            >
              <option value="gemini-3.5-flash-lite">gemini-3.5-flash-lite</option>
              <option value="gemini-3.5-flash">gemini-3.5-flash</option>
              <option value="gemini-2.5-flash">gemini-2.5-flash</option>
              <option value="gemini-2.5-pro">gemini-2.5-pro</option>
            </select>
          </div>

          <div className="grid grid-cols-2 gap-4">
            <div>
              <label htmlFor="settings-temperature" className="block text-xs text-[#A6A29D] mb-1.5">
                Temperature ({settings.temperature})
              </label>
              <input
                id="settings-temperature"
                type="range"
                min="0"
                max="1"
                step="0.1"
                value={settings.temperature}
                onChange={(e) =>
                  setSettings({ ...settings, temperature: parseFloat(e.target.value) })
                }
                className="w-full accent-[#FF805C]"
              />
            </div>
            <div>
              <label htmlFor="settings-max-retries" className="block text-xs text-[#A6A29D] mb-1.5">
                Max Step Retries
              </label>
              <input
                id="settings-max-retries"
                type="number"
                min="0"
                max="5"
                value={settings.max_retries}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    max_retries: Math.max(0, Math.min(5, Number(e.target.value) || 0)),
                  })
                }
                className="w-full px-3 py-2 rounded-md bg-[#191919] border border-[#343434] text-sm text-[#F5F3EF] focus:outline-none focus:border-[#FF805C]"
              />
            </div>
          </div>
        </div>

        <div className="bg-[#202020] border border-[#343434] rounded-lg p-6 space-y-4">
          <h3 className="text-sm font-medium text-[#F5F3EF]">
            Human Approval & Notifications
          </h3>

          <label htmlFor="settings-require-approval" className="flex items-center justify-between gap-4 p-3 rounded-md bg-[#191919] border border-[#343434] cursor-pointer">
            <div>
              <p className="text-sm text-[#F5F3EF]">Require Approval for External Writes</p>
              <p className="text-xs text-[#A6A29D]">
                Pause before Gmail, Calendar, or Browser Automation actions.
              </p>
            </div>
            <input
              id="settings-require-approval"
              type="checkbox"
              checked={settings.require_approval_for_external_writes}
              onChange={(e) =>
                setSettings({
                  ...settings,
                  require_approval_for_external_writes: e.target.checked,
                })
              }
              className="h-4 w-4 accent-[#FF805C]"
            />
          </label>

          <label htmlFor="settings-notify-complete" className="flex items-center justify-between gap-4 p-3 rounded-md bg-[#191919] border border-[#343434] cursor-pointer">
            <span className="text-sm text-[#F5F3EF]">Notify on Task Completion</span>
            <input
              id="settings-notify-complete"
              type="checkbox"
              checked={settings.notify_on_completion}
              onChange={(e) =>
                setSettings({ ...settings, notify_on_completion: e.target.checked })
              }
              className="h-4 w-4 accent-[#FF805C]"
            />
          </label>

          <label htmlFor="settings-notify-approval" className="flex items-center justify-between gap-4 p-3 rounded-md bg-[#191919] border border-[#343434] cursor-pointer">
            <span className="text-sm text-[#F5F3EF]">Notify When Approval Needed</span>
            <input
              id="settings-notify-approval"
              type="checkbox"
              checked={settings.notify_on_approval_needed}
              onChange={(e) =>
                setSettings({
                  ...settings,
                  notify_on_approval_needed: e.target.checked,
                })
              }
              className="h-4 w-4 accent-[#FF805C]"
            />
          </label>
        </div>

        <div className="bg-[#202020] border border-[#343434] rounded-lg p-6 space-y-4">
          <h3 className="text-sm font-medium text-[#F5F3EF]">Agent Tool Permissions</h3>
          <div className="space-y-2.5">
            {tools.map((tool) => {
              const enabled = !settings.disabled_tools?.[tool.name];
              const checkboxId = `tool-perm-${tool.name}`;
              return (
                <label
                  key={tool.name}
                  htmlFor={checkboxId}
                  className="flex items-center justify-between p-3 rounded-md bg-[#191919] border border-[#343434] cursor-pointer"
                >
                  <div>
                    <p className="text-sm text-[#F5F3EF]">{tool.display_name}</p>
                    <p className="text-xs font-mono text-[#A6A29D]">{tool.name}</p>
                  </div>
                  <input
                    id={checkboxId}
                    type="checkbox"
                    checked={enabled}
                    onChange={() => toggleToolEnabled(tool.name)}
                    className="h-4 w-4 accent-[#FF805C]"
                  />
                </label>
              );
            })}
          </div>
        </div>

        <div className="bg-[#202020] border border-[#343434] rounded-lg p-6 space-y-4">
          <div>
            <h3 className="text-sm font-medium text-[#F5F3EF]">
              Server Environment Secrets
            </h3>
            <p className="mt-1 text-xs text-[#A6A29D]">
              API keys are configured server-side in <code className="font-mono">.env</code> and never exposed to the browser.
            </p>
          </div>

          <div className="space-y-2">
            {Object.entries(integrations).map(([key, ready]) => (
              <div
                key={key}
                className="flex items-center justify-between p-3 rounded-md bg-[#191919] border border-[#343434]"
              >
                <span className="text-sm capitalize text-[#F5F3EF]">{key}</span>
                <span
                  className={`text-xs font-mono ${
                    ready ? 'text-[#79C99E]' : 'text-[#FFAA80]'
                  }`}
                >
                  {ready ? 'Configured' : 'Not Set'}
                </span>
              </div>
            ))}
          </div>

          <div className="pt-3 border-t border-[#343434] grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="settings-operator-name" className="block text-xs text-[#A6A29D] mb-1">Operator Name</label>
              <input
                id="settings-operator-name"
                type="text"
                value={settings.operator_name}
                onChange={(e) =>
                  setSettings({ ...settings, operator_name: e.target.value })
                }
                className="w-full px-3 py-2 rounded-md bg-[#191919] border border-[#343434] text-sm text-[#F5F3EF] focus:outline-none focus:border-[#FF805C]"
              />
            </div>
            <div>
              <label htmlFor="settings-workspace-label" className="block text-xs text-[#A6A29D] mb-1">Workspace Label</label>
              <input
                id="settings-workspace-label"
                type="text"
                value={settings.workspace_label}
                onChange={(e) =>
                  setSettings({ ...settings, workspace_label: e.target.value })
                }
                className="w-full px-3 py-2 rounded-md bg-[#191919] border border-[#343434] text-sm text-[#F5F3EF] focus:outline-none focus:border-[#FF805C]"
              />
            </div>
          </div>
        </div>
      </div>
    </form>
  );
}
