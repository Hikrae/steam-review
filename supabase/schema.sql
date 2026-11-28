-- =====================================================================
-- 스팀 평가 비교 사이트: 코멘트용 Supabase 설정
-- Supabase 대시보드 > SQL Editor 에 이 파일 내용을 통째로 붙여 넣고 Run 하세요.
-- 여러 번 실행해도 안전합니다.
--
-- 보안 구조
--   * 테이블은 RLS(행 수준 보안)를 켜고 정책을 하나도 주지 않아, 브라우저(anon 키)가
--     테이블을 직접 읽거나 쓸 수 없습니다.
--   * 브라우저는 아래 함수(RPC)만 부를 수 있고, 함수 안에서 길이·금칙어·태그·
--     30초 제한·본인 확인을 검사합니다.
--   * client_id 는 브라우저마다 만든 임의 ID 입니다. 함수는 이 값을 절대 돌려주지
--     않으므로 다른 사람의 ID 를 알아내 그 사람 코멘트를 지울 수 없습니다.
-- =====================================================================

create extension if not exists pgcrypto;

-- ---------- 테이블 ----------
create table if not exists public.allowed_games (
  appid integer primary key
);

create table if not exists public.comments (
  id          uuid primary key default gen_random_uuid(),
  appid       integer not null references public.allowed_games(appid),
  nick        text not null,
  body        text not null,
  tags        text[] not null default '{}',
  client_id   text not null,
  ip          text,
  created_at  timestamptz not null default now()
);
create index if not exists comments_appid_idx on public.comments(appid);
create index if not exists comments_client_idx on public.comments(client_id, created_at desc);
create index if not exists comments_ip_idx on public.comments(ip, created_at desc);

create table if not exists public.comment_votes (
  comment_id uuid not null references public.comments(id) on delete cascade,
  client_id  text not null,
  primary key (comment_id, client_id)
);

create table if not exists public.comment_reports (
  comment_id uuid not null references public.comments(id) on delete cascade,
  client_id  text not null,
  primary key (comment_id, client_id)
);

alter table public.allowed_games   enable row level security;
alter table public.comments        enable row level security;
alter table public.comment_votes   enable row level security;
alter table public.comment_reports enable row level security;
-- 정책을 만들지 않음 = anon/authenticated 는 테이블 직접 접근 불가

-- 사이트에 있는 게임 50개 (data.js 기준). 게임이 바뀌면 여기에 추가하세요.
insert into public.allowed_games(appid) values
  (730),(570),(578080),(271590),(359550),(440),(105600),(252490),(4000),(1172470),
  (1091500),(413150),(2358720),(1174180),(553850),(292030),(1245620),(550),(236390),(227300),
  (1086940),(381210),(739630),(230410),(1085660),(945360),(346110),(242760),(304930),(367520),
  (892970),(1097150),(218620),(1938090),(252950),(2767030),(1623730),(291550),(1966720),(620),
  (322330),(108600),(444090),(264710),(648800),(1172620),(582010),(548430),(1203220),(377160)
on conflict do nothing;

-- ---------- 내부 도우미 ----------
create or replace function public._check_client(p_client text)
returns void language plpgsql immutable as $$
begin
  if p_client is null or p_client !~ '^[A-Za-z0-9-]{8,64}$' then
    raise exception '브라우저 ID가 올바르지 않아요. 새로고침해 주세요.';
  end if;
end $$;

create or replace function public._request_ip()
returns text language plpgsql stable as $$
declare h json;
begin
  begin
    h := current_setting('request.headers', true)::json;
  exception when others then
    return null;
  end;
  return nullif(split_part(coalesce(h->>'x-forwarded-for', h->>'x-real-ip', ''), ',', 1), '');
end $$;

-- ---------- 공개 함수 (브라우저에서 호출) ----------

-- 게임별 코멘트 수 (숨겨진 코멘트 제외)
create or replace function public.comment_counts()
returns table(appid integer, n bigint)
language sql stable security definer set search_path = public as $$
  select c.appid, count(*)
  from comments c
  where (select count(*) from comment_reports r where r.comment_id = c.id) < 3
  group by c.appid;
$$;

-- 한 게임의 코멘트 목록
create or replace function public.list_comments(p_appid integer, p_client text)
returns table(id uuid, nick text, body text, tags text[], created_at timestamptz,
              helpful bigint, hidden boolean, mine boolean, voted boolean, reported boolean)
language sql stable security definer set search_path = public as $$
  with base as (
    select c.*,
      (select count(*) from comment_votes v where v.comment_id = c.id)   as helpful,
      (select count(*) from comment_reports r where r.comment_id = c.id) as reports
    from comments c
    where c.appid = p_appid
  )
  select b.id,
    case when b.reports >= 3 then '' else b.nick end,
    case when b.reports >= 3 then '' else b.body end,
    case when b.reports >= 3 then '{}'::text[] else b.tags end,
    b.created_at, b.helpful, b.reports >= 3,
    b.client_id = p_client,
    exists(select 1 from comment_votes v where v.comment_id = b.id and v.client_id = p_client),
    exists(select 1 from comment_reports r where r.comment_id = b.id and r.client_id = p_client)
  from base b
  order by b.created_at desc
  limit 300;
$$;

-- 코멘트 작성
create or replace function public.add_comment(p_appid integer, p_nick text, p_body text, p_tags text[], p_client text)
returns uuid
language plpgsql volatile security definer set search_path = public as $$
declare
  v_nick text := btrim(coalesce(p_nick, ''));
  v_body text := btrim(coalesce(p_body, ''));
  v_tags text[] := coalesce(p_tags, '{}');
  v_ip text := _request_ip();
  v_flat text;
  v_id uuid;
  banned text[] := array['시발','씨발','ㅅㅂ','병신','ㅂㅅ','개새','좆','니애미','느금','꺼져',
                         '카톡','텔레그램','http://','https://','www.'];
  allowed text[] := array['혼자 추천','친구와 추천','한글화 좋음','한글화 아쉬움','저사양 OK','초보 추천','가격 대비 좋음'];
  w text;
begin
  perform _check_client(p_client);
  if not exists(select 1 from allowed_games g where g.appid = p_appid) then
    raise exception '없는 게임이에요.';
  end if;
  if char_length(v_nick) not between 2 and 16 then raise exception '닉네임은 2~16자로 입력해 주세요.'; end if;
  if char_length(v_body) not between 5 and 500 then raise exception '코멘트는 5~500자로 입력해 주세요.'; end if;
  if cardinality(v_tags) > 3 or not (v_tags <@ allowed) then raise exception '태그가 올바르지 않아요.'; end if;

  v_flat := regexp_replace(lower(v_nick || ' ' || v_body), '\s+', '', 'g');
  foreach w in array banned loop
    if position(w in v_flat) > 0 then raise exception '욕설이나 광고·링크는 남길 수 없어요.'; end if;
  end loop;

  -- 30초에 한 번 (같은 브라우저 또는 같은 IP)
  if exists(select 1 from comments c
            where (c.client_id = p_client or (v_ip is not null and c.ip = v_ip))
              and c.created_at > now() - interval '30 seconds') then
    raise exception '30초 뒤에 다시 남겨 주세요.';
  end if;

  insert into comments(appid, nick, body, tags, client_id, ip)
  values (p_appid, v_nick, v_body, (select coalesce(array_agg(distinct t), '{}') from unnest(v_tags) t), p_client, v_ip)
  returning comments.id into v_id;
  return v_id;
end $$;

-- '도움 됐어요' 누르기/취소
create or replace function public.toggle_vote(p_comment uuid, p_client text)
returns boolean
language plpgsql volatile security definer set search_path = public as $$
declare v_owner text;
begin
  perform _check_client(p_client);
  select client_id into v_owner from comments where id = p_comment;
  if v_owner is null then raise exception '없는 코멘트예요.'; end if;
  if v_owner = p_client then raise exception '내 코멘트에는 누를 수 없어요.'; end if;
  delete from comment_votes where comment_id = p_comment and client_id = p_client;
  if found then return false; end if;
  insert into comment_votes(comment_id, client_id) values (p_comment, p_client);
  return true;
end $$;

-- 신고 (같은 사람은 한 번만)
create or replace function public.report_comment(p_comment uuid, p_client text)
returns void
language plpgsql volatile security definer set search_path = public as $$
declare v_owner text;
begin
  perform _check_client(p_client);
  select client_id into v_owner from comments where id = p_comment;
  if v_owner is null then raise exception '없는 코멘트예요.'; end if;
  if v_owner = p_client then raise exception '내 코멘트는 신고할 수 없어요.'; end if;
  insert into comment_reports(comment_id, client_id) values (p_comment, p_client) on conflict do nothing;
end $$;

-- 내 코멘트 삭제
create or replace function public.delete_comment(p_comment uuid, p_client text)
returns void
language plpgsql volatile security definer set search_path = public as $$
begin
  perform _check_client(p_client);
  delete from comments where id = p_comment and client_id = p_client;
  if not found then raise exception '내 코멘트만 지울 수 있어요.'; end if;
end $$;

-- ---------- 권한 ----------
revoke all on function public._check_client(text) from public, anon, authenticated;
revoke all on function public._request_ip() from public, anon, authenticated;
revoke all on function public.comment_counts() from public;
revoke all on function public.list_comments(integer, text) from public;
revoke all on function public.add_comment(integer, text, text, text[], text) from public;
revoke all on function public.toggle_vote(uuid, text) from public;
revoke all on function public.report_comment(uuid, text) from public;
revoke all on function public.delete_comment(uuid, text) from public;
grant execute on function public.comment_counts() to anon, authenticated;
grant execute on function public.list_comments(integer, text) to anon, authenticated;
grant execute on function public.add_comment(integer, text, text, text[], text) to anon, authenticated;
grant execute on function public.toggle_vote(uuid, text) to anon, authenticated;
grant execute on function public.report_comment(uuid, text) to anon, authenticated;
grant execute on function public.delete_comment(uuid, text) to anon, authenticated;
