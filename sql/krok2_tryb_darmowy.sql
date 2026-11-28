-- =====================================================================
-- Testy na prawo jazdy — KROK 2: przełącznik „Płatny dostęp”
-- Uruchom RAZ w Supabase (projekt testy-prawo-jazdy), PO kroku 1.
-- Domyślnie program jest BEZPŁATNY (paid_mode = false).
-- =====================================================================

create table if not exists public.app_settings (
  id         int primary key default 1 check (id = 1),     -- zawsze jeden wiersz
  paid_mode  boolean not null default false,               -- false = program bezpłatny
  updated_at timestamptz not null default now()
);
insert into public.app_settings (id, paid_mode) values (1, false) on conflict (id) do nothing;

alter table public.app_settings enable row level security;
drop policy if exists "ustawienia: odczyt" on public.app_settings;
create policy "ustawienia: odczyt" on public.app_settings for select to anon, authenticated using (true);
revoke all on public.app_settings from anon, authenticated;
grant select on public.app_settings to anon, authenticated;   -- zmiana tylko przez funkcję poniżej

-- Administrator włącza / wyłącza płatny dostęp
create or replace function public.set_paid_mode(p_on boolean)
returns boolean language plpgsql security definer set search_path = public as $$
begin
  if not public.is_admin() then raise exception 'Brak uprawnień'; end if;
  if p_on and not (select paid_mode from public.app_settings where id = 1) then
    -- przy włączaniu: każdy kursant ma jeszcze co najmniej 1 dzień, żeby nikt nie stracił dostępu od razu
    update public.profiles set trial_until = greatest(trial_until, now() + interval '1 day');
  end if;
  update public.app_settings set paid_mode = p_on, updated_at = now() where id = 1;
  return p_on;
end $$;

revoke all on function public.set_paid_mode(boolean) from public, anon;
grant execute on function public.set_paid_mode(boolean) to authenticated;
