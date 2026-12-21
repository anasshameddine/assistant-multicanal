-- Un role et un schema par service. Rejouable sans risque.
SELECT format('CREATE ROLE %I LOGIN', t.r)
FROM (VALUES ('auth_svc'), ('channels_svc'), ('ai_svc'), ('suggestions_svc'), ('mlflow_svc')) AS t(r)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = t.r) \gexec

ALTER ROLE auth_svc PASSWORD :'auth_pw';
ALTER ROLE channels_svc PASSWORD :'channels_pw';
ALTER ROLE ai_svc PASSWORD :'ai_pw';
ALTER ROLE suggestions_svc PASSWORD :'suggestions_pw';
ALTER ROLE mlflow_svc PASSWORD :'mlflow_pw';

CREATE SCHEMA IF NOT EXISTS auth AUTHORIZATION auth_svc;
CREATE SCHEMA IF NOT EXISTS channels AUTHORIZATION channels_svc;
CREATE SCHEMA IF NOT EXISTS ai AUTHORIZATION ai_svc;
CREATE SCHEMA IF NOT EXISTS suggestions AUTHORIZATION suggestions_svc;
CREATE SCHEMA IF NOT EXISTS mlflow AUTHORIZATION mlflow_svc;

ALTER ROLE auth_svc SET search_path = auth;
ALTER ROLE channels_svc SET search_path = channels;
ALTER ROLE ai_svc SET search_path = ai;
ALTER ROLE suggestions_svc SET search_path = suggestions;
ALTER ROLE mlflow_svc SET search_path = mlflow;

-- Personne d'autre que les services et l'admin ne touche a la base
REVOKE ALL ON SCHEMA public FROM PUBLIC;
SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database()) \gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO auth_svc, channels_svc, ai_svc, suggestions_svc, mlflow_svc', current_database()) \gexec

\dn
SELECT rolname FROM pg_roles WHERE rolname LIKE '%\_svc' ORDER BY rolname;
