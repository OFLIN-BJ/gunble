-- Base OFLIN pour Gunble : les réponses envoyées par l'application.
--
-- À coller une fois dans Supabase : SQL Editor > New query > Run. On peut le relancer sans risque.
--
-- Sécurité :
--   - l'application ne connaît que la clé PUBLIQUE. Avec elle, on ne peut qu'appeler envoyer() et retirer() :
--     les tables sont fermées (RLS sans aucune règle), personne ne peut les lire ni les modifier directement ;
--   - la clé SECRÈTE ne sert qu'à l'atelier GitHub (secret SUPABASE_CLE_SECRETE du dépôt gunble), jamais ailleurs ;
--   - chaque téléphone a un identifiant tiré au hasard : une voix par téléphone, et nul ne peut écrire à sa place
--     sans connaître cet identifiant.

create table if not exists public.contributeurs (
  appareil    uuid primary key,
  pseudo      text not null default '' check (length(pseudo) <= 60),
  region      text not null default '' check (length(region) <= 80),
  version_app text not null default '' check (length(version_app) <= 20),
  premier     timestamptz not null default now(),
  dernier     timestamptz not null default now()
);

create table if not exists public.contributions (
  id           bigint generated always as identity primary key,
  appareil     uuid not null references public.contributeurs (appareil) on delete cascade,
  bloc         text not null,   -- reponses, collecte, explications, ajouts, aime, revoir (contrainte plus bas)
  cle          text not null check (length(cle) between 1 and 200),
  mot          text not null default '' check (length(mot) <= 200),
  verdict      text not null check (verdict in ('juste', 'faux', 'corrige', 'propose', 'sais_pas', 'pas_gun')),
  sens         text not null default '' check (length(sens) <= 500),
  gun          text not null default '' check (length(gun) <= 200),
  exemple      text not null default '' check (length(exemple) <= 500),
  note         text not null default '' check (length(note) <= 500),
  date_reponse timestamptz not null,
  recu         timestamptz not null default now(),
  unique (appareil, bloc, cle)
);
create index if not exists contributions_recu on public.contributions (recu);
-- « aime » : le bouton J'aime d'une définition (une voix pour, un compteur à part), ou d'une proposition (cle <mot>#<id>)
-- « revoir » : une autre définition ou un exemple proposé depuis une fiche (cle <mot>~<horodatage> : une ligne par proposition)
alter table public.contributions drop constraint if exists contributions_bloc_check;
alter table public.contributions add constraint contributions_bloc_check
  check (bloc in ('reponses', 'collecte', 'explications', 'ajouts', 'aime', 'revoir'));

alter table public.contributeurs enable row level security;
alter table public.contributions enable row level security;
revoke all on public.contributeurs, public.contributions from anon, authenticated;
-- la clé secrète (rôle service_role) lit tout ; les nouveaux projets Supabase ne le lui accordent plus d'office
grant select, insert, update, delete on public.contributeurs, public.contributions to service_role;

-- Envoi d'un lot de réponses (400 au plus). Une réponse déjà reçue est remplacée par la nouvelle.
create or replace function public.envoyer(
  p_appareil uuid, p_pseudo text, p_region text, p_accord boolean, p_version text, p_reponses jsonb
) returns integer
language plpgsql security definer set search_path = public as $$
declare
  n integer;
  aujourdhui integer;
begin
  if p_accord is not true then
    raise exception 'accord requis';
  end if;
  if jsonb_typeof(p_reponses) <> 'array' or jsonb_array_length(p_reponses) > 400 then
    raise exception 'lot invalide';
  end if;
  -- garde-fou contre les envois en masse
  select count(*) into aujourdhui from contributions where appareil = p_appareil and recu > now() - interval '1 day';
  if aujourdhui > 3000 then
    raise exception 'trop d''envois aujourd''hui';
  end if;
  insert into contributeurs (appareil, pseudo, region, version_app)
  values (p_appareil, left(trim(coalesce(p_pseudo, '')), 60), left(trim(coalesce(p_region, '')), 80), left(coalesce(p_version, ''), 20))
  on conflict (appareil) do update
    set pseudo = excluded.pseudo, region = excluded.region, version_app = excluded.version_app, dernier = now();
  insert into contributions (appareil, bloc, cle, mot, verdict, sens, gun, exemple, note, date_reponse)
  select p_appareil, r ->> 'bloc', left(r ->> 'cle', 200), left(coalesce(r ->> 'mot', ''), 200), r ->> 'verdict',
         left(coalesce(r ->> 'sens', ''), 500), left(coalesce(r ->> 'gun', ''), 200), left(coalesce(r ->> 'exemple', ''), 500),
         left(coalesce(r ->> 'note', ''), 500), coalesce((r ->> 'date')::timestamptz, now())
  from jsonb_array_elements(p_reponses) as r
  on conflict (appareil, bloc, cle) do update
    set mot = excluded.mot, verdict = excluded.verdict, sens = excluded.sens, gun = excluded.gun, exemple = excluded.exemple,
        note = excluded.note, date_reponse = excluded.date_reponse, recu = now();
  get diagnostics n = row_count;
  return n;
end $$;

-- Une réponse annulée sur le téléphone.
create or replace function public.retirer(p_appareil uuid, p_bloc text, p_cle text) returns void
language sql security definer set search_path = public as $$
  delete from contributions where appareil = p_appareil and bloc = p_bloc and cle = p_cle;
$$;

revoke all on function public.envoyer(uuid, text, text, boolean, text, jsonb) from public;
revoke all on function public.retirer(uuid, text, text) from public;
grant execute on function public.envoyer(uuid, text, text, boolean, text, jsonb) to anon;
grant execute on function public.retirer(uuid, text, text) to anon;
