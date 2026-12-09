import { useEffect, useState } from 'react';
import { ExternalLink, RefreshCw, Shield } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import { fetchTools, startGoogleOAuth, testToolConnection } from '../services/api';

const STATUS_COLORS = {
  Connected: 'text-[#79C99E]',
  'Missing Credentials': 'text-[#FFAA80]',
  'Connection Failed': 'text-red-400',
  'Permission Required': 'text-[#FF805C]',
};

export default function ToolsPage() {
  const [tools, setTools] = useState([]);
  const [loading, setLoading] = useState(true);
  const [testingMap, setTestingMap] = useState({});
  const [error, setError] = useState(null);

  async function loadTools() {
    try {
      const list = await fetchTools();
      setTools(list);
      setError(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadTools();
  }, []);

  async function handleTest(toolName) {
    setTestingMap((prev) => ({ ...prev, [toolName]: true }));
    setError(null);
    try {
      await testToolConnection(toolName);
      await loadTools();
    } catch (err) {
      setError(err.message);
    } finally {
      setTestingMap((prev) => ({ ...prev, [toolName]: false }));
    }
  }

  async function handleGoogleOAuth() {
    setError(null);
    try {
      const { auth_url } = await startGoogleOAuth();
      window.location.href = auth_url;
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div>
      <PageHeader
        eyebrow="Capabilities"
        title="Tools & Integrations"
        description="Controlled tool registry with permission gating, Google OAuth, and live connectivity verification."
      />

      {error && (
        <div
          role="alert"
          className="mb-6 p-4 rounded-md bg-red-500/10 border border-red-500/40 text-sm text-red-300"
        >
          {error}
        </div>
      )}

      {loading && (
        <p aria-busy="true" className="text-sm text-[#A6A29D] mb-4">
          Loading tool registry...
        </p>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {tools.map((tool) => {
          const isTesting = Boolean(testingMap[tool.name]);
          const statusLabel = !tool.enabled
            ? 'Disabled by Policy'
            : tool.connection_status || 'Missing Credentials';
          const statusColor = !tool.enabled
            ? 'text-[#A6A29D]'
            : STATUS_COLORS[statusLabel] || 'text-[#FFAA80]';
          const isGoogleTool = tool.name === 'gmail' || tool.name === 'google_calendar';

          return (
            <div
              key={tool.name}
              className="bg-[#202020] border border-[#343434] rounded-lg p-6 flex flex-col justify-between"
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <p className="text-xs uppercase tracking-[0.15em] text-[#A6A29D]">
                    {tool.category}
                  </p>
                  {tool.requires_approval && (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-mono bg-[#FF805C]/15 text-[#FF805C] border border-[#FF805C]/40">
                      <Shield size={10} aria-hidden="true" />
                      Approval
                    </span>
                  )}
                </div>

                <h3 className="mt-2 text-lg font-medium text-[#F5F3EF]">
                  {tool.display_name}
                </h3>
                <p className="mt-2 text-xs text-[#A6A29D] leading-relaxed">
                  {tool.description}
                </p>

                {tool.status_message && (
                  <p className="mt-3 text-xs text-[#A6A29D] bg-[#191919] border border-[#343434] rounded px-3 py-2">
                    {tool.status_message}
                  </p>
                )}
              </div>

              <div className="mt-5 pt-4 border-t border-[#343434] space-y-3">
                <div aria-live="polite" className="flex items-center justify-between gap-2">
                  <span className={`text-xs font-mono ${statusColor}`}>
                    {statusLabel}
                  </span>
                  <span className="text-[11px] font-mono text-[#A6A29D]">
                    {tool.name}
                  </span>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={isTesting}
                    aria-label={`Test connection for ${tool.display_name}`}
                    onClick={() => handleTest(tool.name)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#191919] border border-[#343434] text-xs text-[#F5F3EF] hover:border-[#FF805C] disabled:opacity-50 transition-colors"
                  >
                    <RefreshCw size={12} aria-hidden="true" className={isTesting ? 'animate-spin' : ''} />
                    {isTesting ? 'Testing...' : 'Test Connection'}
                  </button>

                  {isGoogleTool && statusLabel === 'Permission Required' && (
                    <button
                      type="button"
                      onClick={handleGoogleOAuth}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#FF805C] text-[#111111] text-xs font-medium hover:bg-[#FFAA80] transition-colors"
                    >
                      <ExternalLink size={12} aria-hidden="true" />
                      Connect Google OAuth
                    </button>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
