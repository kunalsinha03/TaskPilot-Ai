import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Plus, Search, Trash2 } from 'lucide-react';
import PageHeader from '../components/PageHeader';
import { createMemory, deleteMemory, fetchMemories } from '../services/api';

const CATEGORIES = [
  { value: '', label: 'All' },
  { value: 'preference', label: 'Preferences' },
  { value: 'task_context', label: 'Task Context' },
  { value: 'execution_summary', label: 'Execution Summaries' },
  { value: 'fact', label: 'Facts' },
];

export default function MemoryPage() {
  const [memories, setMemories] = useState([]);
  const [loading, setLoading] = useState(true);
  const [category, setCategory] = useState('');
  const [search, setSearch] = useState('');
  const [title, setTitle] = useState('');
  const [content, setContent] = useState('');
  const [newCategory, setNewCategory] = useState('preference');
  const [tagsInput, setTagsInput] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  async function loadMemories() {
    setLoading(true);
    try {
      const data = await fetchMemories({ category, search });
      setMemories(data);
      setError(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadMemories();
  }, [category, search]);

  async function handleCreate(e) {
    e.preventDefault();
    if (!title.trim() || !content.trim() || saving) return;
    setSaving(true);
    setError(null);
    try {
      const tags = tagsInput
        .split(',')
        .map((t) => t.trim())
        .filter(Boolean);
      await createMemory({
        title: title.trim(),
        content: content.trim(),
        category: newCategory,
        tags,
      });
      setTitle('');
      setContent('');
      setTagsInput('');
      await loadMemories();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(id) {
    try {
      await deleteMemory(id);
      setMemories((prev) => prev.filter((m) => m.id !== id));
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div>
      <PageHeader
        eyebrow="Context Store"
        title="AI Memory"
        description="Persistent user preferences, task context, and verified execution summaries retrieved automatically during agent planning."
      />

      {error && (
        <p role="alert" className="mb-4 text-sm text-[#FF805C]">{error}</p>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-4">
          <div className="flex flex-col sm:flex-row gap-3">
            <div className="relative flex-1">
              <Search
                size={15}
                aria-hidden="true"
                className="absolute left-3.5 top-1/2 -translate-y-1/2 text-[#A6A29D]"
              />
              <input
                type="text"
                aria-label="Search saved memories and tags"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search saved memories and tags..."
                className="w-full pl-10 pr-4 py-2.5 rounded-md bg-[#202020] border border-[#343434] text-sm text-[#F5F3EF] placeholder-[#A6A29D] focus:outline-none focus:border-[#FF805C]"
              />
            </div>
          </div>

          <div role="group" aria-label="Memory category filters" className="flex flex-wrap gap-2">
            {CATEGORIES.map((item) => (
              <button
                key={item.value || 'all'}
                type="button"
                aria-pressed={category === item.value}
                onClick={() => setCategory(item.value)}
                className={`px-3 py-1.5 rounded-md text-xs border transition-colors ${
                  category === item.value
                    ? 'bg-[#FF805C]/15 text-[#FF805C] border-[#FF805C]'
                    : 'bg-[#202020] text-[#A6A29D] border-[#343434] hover:text-[#F5F3EF]'
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>

          <section aria-label="Saved Memories" aria-busy={loading} className="space-y-3">
            {loading ? (
              <div className="bg-[#202020] border border-[#343434] rounded-lg p-6">
                <p className="text-sm text-[#A6A29D]">Loading saved memories...</p>
              </div>
            ) : memories.length === 0 ? (
              <div className="bg-[#202020] border border-[#343434] rounded-lg p-6">
                <p className="text-sm text-[#A6A29D]">
                  No memories stored yet. Add persistent preferences on the right, or complete tasks in AI Workspace to automatically record verified summaries.
                </p>
              </div>
            ) : (
              memories.map((mem) => (
                <div
                  key={mem.id}
                  className="bg-[#202020] border border-[#343434] rounded-lg p-5"
                >
                  <div className="flex items-start justify-between gap-4">
                    <div>
                      <span className="inline-block px-2 py-0.5 rounded text-[10px] font-mono uppercase bg-[#191919] border border-[#343434] text-[#FFAA80]">
                        {mem.category.replace(/_/g, ' ')}
                      </span>
                      <h3 className="mt-2 text-base font-medium text-[#F5F3EF]">
                        {mem.title}
                      </h3>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleDelete(mem.id)}
                      aria-label={`Delete ${mem.title}`}
                      className="p-1.5 rounded text-[#A6A29D] hover:text-[#FF805C] hover:bg-[#191919] transition-colors"
                    >
                      <Trash2 size={15} aria-hidden="true" />
                    </button>
                  </div>

                  <p className="mt-2 text-sm text-[#A6A29D] whitespace-pre-wrap">
                    {mem.content}
                  </p>

                  <div className="mt-4 flex flex-wrap items-center justify-between gap-2 text-xs text-[#A6A29D]">
                    <div className="flex flex-wrap gap-1.5">
                      {mem.tags?.map((tag) => (
                        <span
                          key={tag}
                          className="px-2 py-0.5 rounded bg-[#191919] border border-[#343434] font-mono text-[11px]"
                        >
                          #{tag}
                        </span>
                      ))}
                    </div>
                    {mem.source_task_id && (
                      <Link
                        to={`/workspace?task=${mem.source_task_id}`}
                        className="font-mono text-[#FF805C] hover:underline"
                      >
                        task: {mem.source_task_id}
                      </Link>
                    )}
                  </div>
                </div>
              ))
            )}
          </section>
        </div>

        <form
          onSubmit={handleCreate}
          className="bg-[#202020] border border-[#343434] rounded-lg p-6 h-fit space-y-4"
        >
          <h3 className="text-xs uppercase tracking-[0.15em] text-[#A6A29D]">
            Save Context or Preference
          </h3>

          <div>
            <label htmlFor="memory-category" className="block text-xs text-[#A6A29D] mb-1.5">Category</label>
            <select
              id="memory-category"
              value={newCategory}
              onChange={(e) => setNewCategory(e.target.value)}
              className="w-full px-3 py-2 rounded-md bg-[#191919] border border-[#343434] text-sm text-[#F5F3EF] focus:outline-none focus:border-[#FF805C]"
            >
              <option value="preference">Preference</option>
              <option value="task_context">Task Context</option>
              <option value="fact">Fact</option>
            </select>
          </div>

          <div>
            <label htmlFor="memory-title" className="block text-xs text-[#A6A29D] mb-1.5">Title</label>
            <input
              id="memory-title"
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g., Weekly Brief Formatting"
              className="w-full px-3 py-2 rounded-md bg-[#191919] border border-[#343434] text-sm text-[#F5F3EF] placeholder-[#A6A29D] focus:outline-none focus:border-[#FF805C]"
            />
          </div>

          <div>
            <label htmlFor="memory-content" className="block text-xs text-[#A6A29D] mb-1.5">Content</label>
            <textarea
              id="memory-content"
              rows={4}
              value={content}
              onChange={(e) => setContent(e.target.value)}
              placeholder="Always summarize repository reports in 3 concise bullet points..."
              className="w-full px-3 py-2 rounded-md bg-[#191919] border border-[#343434] text-sm text-[#F5F3EF] placeholder-[#A6A29D] focus:outline-none focus:border-[#FF805C]"
            />
          </div>

          <div>
            <label htmlFor="memory-tags" className="block text-xs text-[#A6A29D] mb-1.5">
              Tags (comma-separated)
            </label>
            <input
              id="memory-tags"
              type="text"
              value={tagsInput}
              onChange={(e) => setTagsInput(e.target.value)}
              placeholder="brief, github, formatting"
              className="w-full px-3 py-2 rounded-md bg-[#191919] border border-[#343434] text-sm text-[#F5F3EF] placeholder-[#A6A29D] focus:outline-none focus:border-[#FF805C]"
            />
          </div>

          <button
            type="submit"
            disabled={!title.trim() || !content.trim() || saving}
            className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-md bg-[#FF805C] text-[#111111] text-sm font-medium hover:bg-[#FFAA80] disabled:opacity-40 transition-colors"
          >
            <Plus size={15} aria-hidden="true" />
            {saving ? 'Saving...' : 'Save Memory'}
          </button>
        </form>
      </div>
    </div>
  );
}
