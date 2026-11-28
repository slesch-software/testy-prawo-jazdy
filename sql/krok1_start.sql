-- =====================================================================
-- Testy na prawo jazdy — KROK 1: konta, dostęp, postępy, kody dostępu
-- Uruchom RAZ w Supabase: SQL Editor → New query → wklej całość → Run
-- =====================================================================

-- ---------- Tabele ----------
create table if not exists public.profiles (
  id           uuid primary key references auth.users on delete cascade,
  email        text,
  role         text not null default 'kursant' check (role in ('kursant','admin')),
  trial_until  timestamptz not null default now() + interval '1 day',   -- darmowy okres próbny (1 dzień)
  access_until timestamptz,                                             -- opłacony dostęp
  created_at   timestamptz not null default now()
);

create table if not exists public.progress (
  user_id    uuid primary key references auth.users on delete cascade,
  data       jsonb not null default '{}'::jsonb,   -- {"nr_pytania": {"g":1,"b":0,"last":1}, ...}
  cat        text not null default 'B',
  updated_at timestamptz not null default now()
);

create table if not exists public.exams (
  id         bigint generated always as identity primary key,
  user_id    uuid not null default auth.uid() references auth.users on delete cascade,
  cat        text not null,
  pts        int  not null check (pts between 0 and 74),
  good       int  not null check (good between 0 and 32),
  created_at timestamptz not null default now()
);
create index if not exists exams_user_idx on public.exams (user_id, created_at desc);

create table if not exists public.codes (
  code       text primary key,
  school     text not null,                         -- dla kogo (np. nazwa szkoły jazdy)
  days       int  not null check (days between 1 and 366),
  created_at timestamptz not null default now(),
  used_by    uuid references auth.users on delete set null,
  used_at    timestamptz
);

-- ---------- Dostęp przez API (działa także przy wyłączonym „Grant API access automatically”) ----------
revoke all on public.profiles, public.progress, public.exams, public.codes from anon;
revoke all on public.codes from authenticated;
grant select                 on public.profiles to authenticated;
grant select, insert, update on public.progress to authenticated;
grant select, insert         on public.exams    to authenticated;

-- ---------- Zabezpieczenia (RLS): każdy widzi tylko swoje dane ----------
alter table public.profiles enable row level security;
alter table public.progress enable row level security;
alter table public.exams    enable row level security;
alter table public.codes    enable row level security;   -- brak zasad = dostęp tylko przez funkcje poniżej

drop policy if exists "profil: odczyt własnego" on public.profiles;
create policy "profil: odczyt własnego" on public.profiles
  for select to authenticated using (id = auth.uid());
-- Brak zasady UPDATE: daty dostępu zmieniają tylko funkcje (kod, płatność), nie przeglądarka.

drop policy if exists "postępy: odczyt" on public.progress;
drop policy if exists "postępy: dodanie" on public.progress;
drop policy if exists "postępy: zmiana" on public.progress;
create policy "postępy: odczyt"  on public.progress for select to authenticated using (user_id = auth.uid());
create policy "postępy: dodanie" on public.progress for insert to authenticated with check (user_id = auth.uid());
create policy "postępy: zmiana"  on public.progress for update to authenticated using (user_id = auth.uid()) with check (user_id = auth.uid());

drop policy if exists "egzaminy: odczyt" on public.exams;
drop policy if exists "egzaminy: dodanie" on public.exams;
create policy "egzaminy: odczyt"  on public.exams for select to authenticated using (user_id = auth.uid());
create policy "egzaminy: dodanie" on public.exams for insert to authenticated with check (user_id = auth.uid());

-- ---------- Nowe konto → profil z 1 dniem za darmo ----------
create or replace function public.handle_new_user()
returns trigger language plpgsql security definer set search_path = public as $$
begin
  insert into public.profiles (id, email) values (new.id, new.email)
  on conflict (id) do nothing;
  return new;
end $$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users for each row execute function public.handle_new_user();

-- ---------- Czy zalogowany to administrator (Ty) ----------
create or replace function public.is_admin()
returns boolean language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.profiles where id = auth.uid() and role = 'admin');
$$;

-- ---------- Kursant wpisuje kod dostępu ----------
create or replace function public.redeem_code(p_code text)
returns timestamptz language plpgsql security definer set search_path = public as $$
declare
  c public.codes;
  p public.profiles;
  new_until timestamptz;
begin
  if auth.uid() is null then raise exception 'Nie zalogowano'; end if;
  select * into c from public.codes where code = upper(trim(p_code)) for update;
  if not found then raise exception 'Nieprawidłowy kod'; end if;
  if c.used_by is not null then raise exception 'Ten kod został już wykorzystany'; end if;
  select * into p from public.profiles where id = auth.uid() for update;
  -- dni z kodu liczą się od końca obecnego dostępu (próbnego lub opłaconego), jeśli jeszcze trwa
  new_until := greatest(now(), coalesce(p.access_until, now()), p.trial_until) + make_interval(days => c.days);
  update public.profiles set access_until = new_until where id = auth.uid();
  update public.codes set used_by = auth.uid(), used_at = now() where code = c.code;
  return new_until;
end $$;

-- ---------- Administrator generuje kody (np. pakiet dla szkoły) ----------
create or replace function public.create_codes(p_school text, p_days int, p_count int)
returns setof text language plpgsql security definer set search_path = public, extensions as $$
declare
  alphabet constant text := 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';  -- bez 0/O i 1/I, żeby nie myliły się
  i int; k int; b bytea; c text;
begin
  if not public.is_admin() then raise exception 'Brak uprawnień'; end if;
  if p_count < 1 or p_count > 500 then raise exception 'Liczba kodów: od 1 do 500'; end if;
  if p_days < 1 or p_days > 366 then raise exception 'Liczba dni: od 1 do 366'; end if;
  for i in 1..p_count loop
    loop
      b := gen_random_bytes(8);
      c := '';
      for k in 0..7 loop
        c := c || substr(alphabet, (get_byte(b, k) % 32) + 1, 1);
        if k = 3 then c := c || '-'; end if;
      end loop;
      begin
        insert into public.codes (code, school, days) values (c, trim(p_school), p_days);
        exit;
      exception when unique_violation then
        -- bardzo rzadkie powtórzenie — losuj jeszcze raz
      end;
    end loop;
    return next c;
  end loop;
end $$;

-- ---------- Administrator przegląda kody ----------
create or replace function public.admin_codes()
returns table (code text, school text, days int, created_at timestamptz, used_at timestamptz, used_email text)
language sql stable security definer set search_path = public as $$
  select c.code, c.school, c.days, c.created_at, c.used_at, p.email
  from public.codes c left join public.profiles p on p.id = c.used_by
  where public.is_admin()
  order by c.created_at desc, c.code
  limit 1000;
$$;

-- ---------- Kto może wywoływać funkcje ----------
revoke all on function public.redeem_code(text)            from public, anon;
revoke all on function public.create_codes(text, int, int) from public, anon;
revoke all on function public.admin_codes()                from public, anon;
revoke all on function public.is_admin()                   from public, anon;
grant execute on function public.redeem_code(text)            to authenticated;
grant execute on function public.create_codes(text, int, int) to authenticated;
grant execute on function public.admin_codes()                to authenticated;
grant execute on function public.is_admin()                   to authenticated;

-- =====================================================================
-- PO URUCHOMIENIU: zarejestruj się w programie swoim e-mailem, a potem
-- uruchom poniższą linijkę (z Twoim adresem), żeby zostać administratorem:
--
--   update public.profiles set role = 'admin' where email = 'TWOJ@EMAIL.pl';
-- =====================================================================
