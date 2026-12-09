-- Supabase PostgreSQL schema for TaskPilot AI (Phase 7 persistence)

create table if not exists public.tasks (
  id text primary key,
  objective text not null,
  priority text not null default 'normal',
  status text not null default 'pending',
  current_stage text not null,
  plan jsonb,
  logs jsonb not null default '[]'::jsonb,
  verification jsonb,
  final_output text,
  pending_approval_step_id text,
  error text,
  duration_ms integer,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.memories (
  id text primary key,
  title text not null,
  content text not null,
  category text not null default 'task_context',
  tags jsonb not null default '[]'::jsonb,
  source_task_id text references public.tasks(id) on delete set null,
  created_at timestamptz not null default now()
);

create index if not exists idx_tasks_created_at on public.tasks (created_at desc);
create index if not exists idx_memories_category on public.memories (category);
