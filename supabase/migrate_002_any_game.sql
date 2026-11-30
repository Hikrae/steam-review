-- 002: 게임 목록이 매주 바뀌어도 코멘트를 받을 수 있게, 고정 게임 목록(allowed_games) 검사를 없앱니다.
-- 이미 schema.sql 을 실행한 프로젝트에서 한 번만 실행하세요. (새 프로젝트는 schema.sql 만 실행하면 됩니다)

alter table public.comments drop constraint if exists comments_appid_fkey;
drop table if exists public.allowed_games;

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
  if p_appid is null or p_appid not between 1 and 99999999 then
    raise exception '없는 게임이에요.';
  end if;
  if char_length(v_nick) not between 2 and 16 then raise exception '닉네임은 2~16자로 입력해 주세요.'; end if;
  if char_length(v_body) not between 5 and 500 then raise exception '코멘트는 5~500자로 입력해 주세요.'; end if;
  if cardinality(v_tags) > 3 or not (v_tags <@ allowed) then raise exception '태그가 올바르지 않아요.'; end if;

  v_flat := regexp_replace(lower(v_nick || ' ' || v_body), '\s+', '', 'g');
  foreach w in array banned loop
    if position(w in v_flat) > 0 then raise exception '욕설이나 광고·링크는 남길 수 없어요.'; end if;
  end loop;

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

revoke all on function public.add_comment(integer, text, text, text[], text) from public;
grant execute on function public.add_comment(integer, text, text, text[], text) to anon, authenticated;
