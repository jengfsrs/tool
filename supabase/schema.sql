-- Practice exams sync. Paste into Supabase > SQL Editor > New query and press Run. Safe to run again.
-- One row per saved key (history, qstats, FSRS cards, settings ...), the same {k, j, t} the page kept in the
-- claude.ai artifact db: k = key, j = the value as JSON text, t = when the device changed it (ms).

create table if not exists public.exam_docs (
  user_id    uuid        not null default auth.uid() references auth.users on delete cascade,
  k          text        not null check (length(k) <= 300),
  j          text        not null check (length(j) <= 1000000),
  t          bigint      not null default 0,
  updated_at timestamptz not null default now(),
  primary key (user_id, k)
);

alter table public.exam_docs enable row level security;
drop policy if exists "own rows" on public.exam_docs;
create policy "own rows" on public.exam_docs for all to authenticated
  using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));

-- Save one key. The stored copy is only replaced by one at least as new, so a device that was offline for a
-- week can't undo progress made elsewhere (the page merges qstats, FSRS and logs itself on the next pull).
create or replace function public.push_doc(p_k text, p_j text, p_t bigint) returns void
language sql security invoker set search_path = '' as $$
  insert into public.exam_docs (user_id, k, j, t, updated_at)
  values (auth.uid(), p_k, p_j, p_t, now())
  on conflict (user_id, k) do update
    set j = excluded.j, t = excluded.t, updated_at = now()
    where public.exam_docs.t <= excluded.t;
$$;

revoke all on public.exam_docs from anon, public;
grant select, insert, update, delete on public.exam_docs to authenticated;
revoke execute on function public.push_doc(text, text, bigint) from anon, public;
grant execute on function public.push_doc(text, text, bigint) to authenticated;

-- Keep-alive for the daily GitHub job (.github/workflows/keepalive.yml): one harmless query that a signed-out
-- visitor may run, so the free project keeps seeing database activity and is not paused.
create or replace function public.keepalive() returns timestamptz
language sql stable security invoker set search_path = '' as $$ select now(); $$;
grant execute on function public.keepalive() to anon, authenticated;
