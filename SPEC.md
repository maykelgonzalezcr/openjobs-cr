# SPEC: OpenJobs CR, observatorio del empleo tech en Costa Rica

Versión 0.2 · 2026-12-20 · Autor: Maykel González

## 1. Propósito
Las vacantes tech de Costa Rica están repartidas entre LinkedIn, portales locales y cientos de sitios de carreras. OpenJobs CR junta cada mañana las vacantes de una lista de empresas que publican por APIs públicas de reclutamiento, las guarda en SQL sin duplicar, genera un reporte con lo nuevo y lo cerrado, y publica una página web simple con las vacantes abiertas. En V2 se agrega lo que mejor encaja con mi perfil.

**Es un índice, no un ATS.** OpenJobs CR muestra datos mínimos de cada vacante y enlaza a la publicación original, donde siempre ocurre la postulación. No aloja vacantes ni recibe postulaciones.

**De uso general.** El repo no contiene preferencias personales. Cada usuario lo personaliza con su propia configuración (qué empresas seguir y, desde V2, su perfil y prioridades); lo personal vive en archivos locales fuera de git.

- **Usuario principal:** yo, como herramienta diaria de búsqueda de empleo.
- **Usuario futuro:** la comunidad tech de Costa Rica (página simple en el MVP, dashboard completo en V3).
- **Fuera de alcance:** LinkedIn, recibir postulaciones y republicar descripciones. El MVP usa solo APIs públicas; desde V2 se puede leer HTML con las condiciones de la sección 7.

## 2. Preguntas que debe responder
Mercado:
1. ¿Cuántas vacantes tech abiertas hay esta semana y cómo cambia mes a mes?
2. ¿Qué empresas y tipos de empresa contratan más?
3. ¿Qué roles crecen (data, software, automatización, nube)?
4. ¿Qué habilidades se piden más? (V2)
5. ¿Qué parte es remota, híbrida o presencial?

Personal:
6. ¿Qué vacantes nuevas encajan con mi perfil hoy? (V2; en el MVP el reporte muestra todas las nuevas)
7. ¿Qué habilidades me faltan para las vacantes que más me interesan? (V2)
8. ¿Cómo va mi embudo: revisadas, aplicadas, entrevistas, ofertas? (V2)

## 3. Flujo del pipeline
Antes de empezar, la corrida diaria descarga el `.db` más reciente (ver 5.3). `run.py` ejecuta, por cada empresa de `config/companies.yaml`:

1. **Fetch:** llama a la API del sistema de la empresa con `httpx` (timeout de 20 s, 3 reintentos con espera exponencial, User-Agent `openjobs-cr/0.x (+URL del repo)`, pausa de 1 s entre empresas).
2. **Guardar crudo:** escribe el JSON recibido en `data/raw/{fecha}/{ats}/{empresa}.json`.
3. **Normalize:** convierte la respuesta a `list[Job]`.
4. **Filter:** aplica el filtro Costa Rica de la sección 6. (V2: en SmartRecruiters, el detalle con la descripción se pedirá después de este paso y solo para las vacantes que quedan.)
5. **Load:** upsert en `jobs` con clave `(source, source_job_id)`. Actualiza `last_seen`. Si la empresa respondió bien, sus vacantes que no aparecieron en esta corrida reciben `closed_at` (ver reglas de cierre en la sección 6).
6. **Registrar la corrida:** una fila en `runs` por empresa, con conteos y error.

Al final:

7. **Report:** genera `reports/{fecha}.md` con las vacantes nuevas, las cerradas, el conteo de ubicaciones ambiguas y las empresas con error. El top por encaje llega en V2.
8. **Export:** genera el JSON público que lee la página web. Se escribe en `web/jobs.json` (archivo generado, fuera de git). Por vacante incluye solo título, empresa, ubicación, `location_match`, `remote_type` (filtro de modalidad en la web), `published_at` (cuándo la publicó la empresa; puede faltar), `first_seen` (cuándo la vimos; siempre existe) y `url` de la publicación original; nunca `description_text`. Orden: las más recientes primero. Desde V2 puede incluir las habilidades detectadas.
9. **Guardar:** la corrida diaria sube el `.db` actualizado (ver 5.3) y publica la página.

Si una empresa falla, se registra el error y el pipeline sigue con la siguiente. Una sola empresa nunca tumba la corrida.

## 4. Fuentes
Endpoints públicos sin autenticación. **Verifica cada uno en la documentación oficial antes de implementarlo** y guarda una respuesta real como fixture.

| ATS | Endpoint | Notas |
| --- | --- | --- |
| Greenhouse | `GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true` | `content=true` trae la descripción |
| Lever | `GET https://api.lever.co/v0/postings/{company}?mode=json` | |
| Ashby | `GET https://api.ashbyhq.com/posting-api/job-board/{board}` | Sin token confirmado: entra al MVP solo si se verifica uno |
| SmartRecruiters | `GET https://api.smartrecruiters.com/v1/companies/{company}/postings` | Paginado (`limit` máx. 100, `offset`). La lista no trae descripción ni enlace público: el enlace se arma como `https://jobs.smartrecruiters.com/{company}/{id}` (formato que la API devuelve en `postingUrl`, no documentado); la descripción solo está en el detalle, una llamada por vacante (V2) |
| Recruitee | `GET https://{company}.recruitee.com/api/offers/` | Pendiente: se implementa cuando haya una empresa real con vacantes para el fixture |

La lista inicial de empresas está en `config/companies.yaml`.

### 4.1 Cobertura y límites
- **Descubrimiento:** ninguna API lista todas las empresas de un ATS; cada token hay que encontrarlo. En el MVP se buscan a mano (búsquedas `site:job-boards.greenhouse.io "Costa Rica"` y equivalentes, CINDEJobs, bolsa de empleo de CPIC) y se confirman en la página oficial de empleos de cada empresa.
- **Sesgo de cobertura:** el proyecto cubre bien startups y empresas tech medianas. Muchas corporaciones grandes en Costa Rica usan Workday, SuccessFactors, Taleo o iCIMS, que no tienen una API pública documentada para listar vacantes; quedan fuera del MVP. Workday es el hueco más grande y se considera para V2 (ver sección 8).
- **Modalidad:** varios ATS no indican si la vacante es remota; en esos casos `remote_type` queda en `unknown`.

## 5. Modelo de datos

### 5.1 `Job` (pydantic): el contrato central
| Campo | Tipo | Regla |
| --- | --- | --- |
| `source` | `Literal["greenhouse","lever","ashby","smartrecruiters","recruitee"]` | |
| `source_job_id` | `str` | ID de la vacante en su sistema |
| `company` | `str` | Nombre como está en `companies.yaml` |
| `title` | `str` | No vacío, sin espacios sobrantes |
| `location_raw` | `str \| None` | Texto original de ubicación |
| `country` | `str \| None` | Código de dos letras: el que trae la API, o `"CR"` si el texto indica Costa Rica. `None` si es ambiguo |
| `remote_type` | `Literal["remote","hybrid","onsite","unknown"]` | |
| `url` | `HttpUrl` | Link público a la vacante |
| `description_text` | `str \| None` | Sin HTML |
| `department` | `str \| None` | |
| `published_at` | `datetime \| None` | En UTC |
| `location_match` | `Literal["cr","latam","ambiguous"] \| None` | Por qué pasó el filtro; lo pone `filters.py` |

### 5.2 SQLite
```sql
CREATE TABLE companies (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  ats TEXT NOT NULL,
  ats_token TEXT NOT NULL
);

CREATE TABLE jobs (
  id INTEGER PRIMARY KEY,
  source TEXT NOT NULL,
  source_job_id TEXT NOT NULL,
  company_id INTEGER NOT NULL REFERENCES companies(id),
  title TEXT NOT NULL,
  location_raw TEXT,
  country TEXT,
  remote_type TEXT NOT NULL,
  url TEXT NOT NULL,
  description_text TEXT,
  department TEXT,
  published_at TEXT,
  location_match TEXT,          -- cr | latam | ambiguous
  first_seen TEXT NOT NULL,
  last_seen TEXT NOT NULL,
  closed_at TEXT,
  UNIQUE (source, source_job_id)
);

CREATE TABLE job_skills (       -- V2
  job_id INTEGER NOT NULL REFERENCES jobs(id),
  skill TEXT NOT NULL,
  PRIMARY KEY (job_id, skill)
);

CREATE TABLE runs (
  id INTEGER PRIMARY KEY,
  run_id TEXT NOT NULL,         -- uno por corrida completa
  company_id INTEGER REFERENCES companies(id),
  started_at TEXT NOT NULL,
  finished_at TEXT,
  jobs_fetched INTEGER,
  jobs_kept INTEGER,            -- tras el filtro de ubicación
  jobs_saved INTEGER,
  status TEXT NOT NULL,         -- ok | error
  error TEXT
);
```

**Conciliación:** para cada empresa con `status = ok`, `jobs_kept` debe ser igual a `jobs_saved`. Si no, la corrida queda marcada como inconsistente en el reporte.

`config/companies.yaml` solo describe dónde leer las vacantes de cada empresa (`name`, `ats`, `token` y, como evidencia, `careers_url` y `verified`); no lleva preferencias personales. Un campo desconocido en el YAML es un error.

### 5.2.1 Fuentes y empresas (diseño para V2)
Hoy `Company` mezcla dos cosas: quién contrata (`name`) y de dónde se lee (`ats`, `token`). Funciona porque cada empresa tiene su propio tablero, pero una bolsa de trabajo (job board) trae muchas empresas en una llamada. En V2, con el primer job board:
- `config/companies.yaml` pasa a `config/sources.yaml`, organizado por fuente.
- El campo `token` se renombra (por ejemplo, `source_id`): no es una credencial sino el identificador público del tablero en la URL (Greenhouse lo llama *board token*, Lever *site*, SmartRecruiters *companyIdentifier*), y el nombre confunde.
- Cada entrada es una unión discriminada de pydantic por `type`: `ats` (exige `company` y `token`; `source` es greenhouse, lever, workday…) o `job_board` (sin token de empresa; `source` es getonboard, remotive…; parámetros como `query`). El tipo decide qué campos son obligatorios, así que no se puede guardar una combinación inconsistente.
- La tabla `companies` queda solo como “quién contrata” y se llena desde la configuración y desde los datos. `jobs.source` sigue diciendo de qué fuente vino cada vacante.
- Hace falta deduplicar la misma vacante entre fuentes: `UNIQUE(source, source_job_id)` solo evita duplicados dentro de una fuente.

### 5.3 Dónde vive la base
La base es un archivo SQLite. GitHub Actions usa una máquina temporal que se borra al terminar, así que el archivo se guarda fuera:
- **MVP:** en un repo privado solo para datos. Cada corrida descarga el `.db`, lo actualiza y lo sube. Actions accede con una deploy key limitada a ese repo, guardada como secret.
- **V2:** en Azure Blob Storage, junto con el JSON crudo.

Si el `.db` no se puede descargar, la corrida falla; nunca empieza con una base vacía sin avisar. La primera base se crea a mano al configurar el repo de datos.

## 6. Reglas de negocio
- **Idempotencia:** correr el pipeline dos veces con las mismas respuestas no duplica vacantes ni cambia `first_seen`. Sí cambian `last_seen` y la tabla `runs`, que suma filas por cada corrida.
- **Cierre:** si una empresa falla, no se cierra ninguna de sus vacantes. Si responde con cero vacantes y antes tenía abiertas, no se cierran en esa corrida: el reporte lo avisa, y se cierran si la siguiente corrida también devuelve cero.
- **Reapertura:** si una vacante con `closed_at` vuelve a aparecer, se limpia `closed_at`.
- **Filtro Costa Rica:** compara palabras completas, sin distinguir tildes ni mayúsculas. Se aplica la primera regla que se cumpla:
  1. La API trae el país en un campo propio: si es CR, entra. Si es otro país, solo entra por la regla 3 (abierta a LATAM); las reglas de "ambigua" no aplican, porque "San Jose" con país US es San José, California.
  2. El texto dice "Costa Rica" o "CR": entra, aunque liste otros lugares.
  3. Menciona LATAM o Latin America y no dice presencial ni híbrida (`remote_type` es `remote` o `unknown`): entra. Los países que la acompañen no importan.
  4. Menciona otro país o estado ("San Jose, CA", "Cartago, Colombia"): se descarta.
  5. Solo dice Heredia, Alajuela o Escazú: entra.
  6. Está vacía, dice "Remote" sin país, o solo dice San José, Cartago o Belén: es ambigua.
  7. Cualquier otra ("Bogotá"): se descarta.
- **Vacante inválida:** si una vacante no cumple el modelo `Job` (por ejemplo, llega sin título), se descarta solo esa y queda anotada en `runs`; el resto de la empresa sigue.
- **Resultado del filtro:** cada vacante que entra guarda en `location_match` por qué entró: `cr` (reglas 1, 2 y 5; además `country = "CR"`), `latam` (regla 3) o `ambiguous` (regla 6). El reporte cuenta cada grupo por separado. Las descartadas no se guardan.
- **Reglas 5 y 6:** "solo dice" significa que, quitando signos de puntuación y la modalidad (Remote, Hybrid, On-site), el texto no tiene ninguna otra palabra. Por eso "San Jose, CA" no es ambigua: cae en la regla 7.
- **Horas:** todo se guarda en UTC; el reporte muestra hora de Costa Rica.

## 7. Uso responsable
- **Primero, APIs públicas documentadas.** Leer HTML, sitemaps o endpoints JSON no documentados (los que usa la propia página, como el de Workday) se permite solo si: (a) el `robots.txt` lo permite; (b) los términos de uso no lo prohíben; (c) no requiere login; (d) hay pausas y un User-Agent identificable; (e) solo se guardan datos de la vacante, nunca datos personales; (f) la web enlaza a la publicación original. LinkedIn queda excluido. Cada fuente de este tipo se revisa y aprueba por separado (en Workday, empresa por empresa), y no entra antes de V2.
- **La descripción no se republica.** `description_text` se guarda solo en la base privada para análisis (habilidades en V2). La web muestra datos mínimos y el enlace a la fuente.
- Una corrida al día, con pausa entre empresas y un User-Agent identificable. Cada empresa recibe una consulta, salvo que su API pagine o exija pedir el detalle por vacante; en ese caso también hay pausa entre llamadas.
- El repo público no contiene datos personales ni la base `.db`.

## 8. Alcance por versión
| Versión | Incluye |
| --- | --- |
| **MVP** | Conectores de Greenhouse, Lever y SmartRecruiters (Recruitee y Ashby cuando se verifique una empresa real), `Job`, SQLite, carga idempotente, filtro CR, tabla `runs`, reporte Markdown, tests con fixtures, CI y corrida diaria en GitHub Actions, base en un repo privado, página web simple en GitHub Pages |
| **V2** | Consultas analíticas de la §2 (mes a mes, empresas que más contratan) en archivos `src/openjobs_cr/sql/*.sql` cargados con `importlib.resources`, cuando las consultas dejen de ser cortas (hoy son constantes en `db.py` y `report.py`), habilidades por vacante (en SmartRecruiters, pidiendo el detalle solo de las vacantes que pasan el filtro), encaje con el perfil de cada usuario (definido en un archivo local fuera de git), import del CSV de mi export de LinkedIn (local, fuera del repo), embudo de postulaciones, base y datos crudos en Azure Blob Storage, descubrimiento de tokens con el índice público de Common Crawl (solo URLs, sin leer páginas), fuente Get on Board (bolsa tech LATAM con API pública), conectores de Workable y Breezy HR si su API pública está documentada, conector de Workday (primero el sitemap que cada empresa publica para robots; si no alcanza, el endpoint JSON interno), revisando `robots.txt` y términos de cada empresa |
| **V3** | Dashboard público completo, tendencias mensuales, librería de conectores publicada en PyPI, cobertura contra el directorio de Zona Franca de PROCOMER |

## 9. Orden de construcción (MVP)
1. Repo, `pyproject.toml`, ruff, pytest, `.gitignore`.
2. `models.py`: `Job` y `Company`, con tests de validación.
3. Fixture real de Greenhouse (una empresa) y `normalize_greenhouse` con TDD.
4. `db.py`: esquema y `save_jobs` idempotente, con TDD (el test "cargar dos veces no duplica").
5. `filters.py` con TDD (casos: "San José, Costa Rica", "San Jose, CA", "San José", "Remote - LATAM", "Remote", "Bogotá", "CRM", vacío).
6. `fetch_greenhouse` (capa delgada de red) y `run.py` para una empresa.
7. CI en GitHub Actions.
8. Conectores de Lever y SmartRecruiters, cada uno con su fixture y TDD. Recruitee y Ashby, cuando se verifique una empresa real que los use.
9. Cierre de vacantes, reapertura y tabla `runs`.
10. `report.py`, el repo privado de datos y el workflow diario (12:17 UTC; a la hora en punto hay más retrasos).
11. Export a JSON y página web simple.

## 10. Criterios de terminado del MVP
- [ ] Corre solo cada día en GitHub Actions durante 7 días seguidos.
- [ ] Correrlo dos veces el mismo día no duplica vacantes.
- [ ] Los conteos por empresa concilian, o el error queda en `runs`.
- [ ] Cada conector tiene tests con fixture real y pasan en CI.
- [ ] La página web muestra las vacantes abiertas de la última corrida, sin datos personales ni descripciones, y cada una enlaza a su publicación original.
- [ ] Una persona que no soy yo lo puede correr siguiendo el README.
- [ ] Puedo explicar cada archivo sin ayuda.

## 11. Decisiones
**Tomadas:**
- Nombre: `openjobs-cr` (repo público en GitHub). Ya existen otros proyectos llamados "openjobs"; el sufijo lo distingue.
- El reporte Markdown diario es privado: vive en el repo de datos junto a la base. Trae errores y ubicaciones ambiguas, que son ruido para el público; lo público es la página web.

**Abiertas:**
- Cómo calcular el encaje con mi perfil (V2).

## 12. Stack
- **Pipeline:** Python 3.12, httpx, pydantic v2, PyYAML y sqlite3 (stdlib).
- **Desarrollo:** uv (versión de Python y dependencias), pytest y ruff.
- **Ejecución:** GitHub Actions.
- **Web:** HTML, CSS y JavaScript sin framework, en GitHub Pages. Lee el JSON que genera el pipeline; no hay servidor.
- **Nube (V2):** Azure Blob Storage.
