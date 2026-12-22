# 04 – Open questions

Q1 to Q12 are answered, and the plan is updated to match. **Q13 to Q16 are follow-ups** raised by those answers. None of them blocks Phase 1 in Docker.

---

## Needed before any code

### Q1 Is the brief complete?

It ends at section 2.2, but the header promises a surrogate-key implementation pattern. Are there more sections?

- **Default:** treat what's there as the whole brief.
- **Answer:** assume ends at 2.2

### Q2 Surrogate keys

The header says integer keys in Silver. The body says hash keys in Gold. Which did you intend, and does anything already rely on integer keys?

- **Default:** hash-derived `BIGINT` keys in Gold ([D5](03-decisions.md#d5-surrogate-keys)).
- **Answer:** hash-derived `BIGINT` keys in Gold

### Q3 Are you happy with the three departures from the brief?

1. No Polars in v1 ([D2](03-decisions.md#d2-processing-engine)).
2. Gold as ordinary Delta tables, not materialized views by default ([D7](03-decisions.md#d7-gold-tables)).
3. `fabric-cicd` in place of Deployment Pipelines ([D9](03-decisions.md#d9-deployment)).

- **Default:** yes to all three.
- **Answer:** yes to all three

### Q4 What is this for, and how big is it?

This affects almost everything else.

- Is it for a specific organisation, a reusable product, or a learning project?
- Roughly how many sources and entities, now and in a year?
- How big are the largest tables, and how many rows change a day?
- How often must data refresh, and by when?
- **Default:** up to about 100 entities, largest table in the tens of millions of rows, nightly refresh.
- **Answer:** a learning project that will be used by my organisation and could be open-sourced eventually, around 100 entities is fine, say 30 sources and a growth of 10% per year

---

## Needed before real data or a real workspace

### Q5 PII masking and erasure

- Which laws or policies apply (UK GDPR, for example)?
- Does anyone ever need the original values back? If so, masking isn't enough and we need a protected lookup.
- When someone asks to be erased, what must happen to Landing and Bronze? The options are:
  1. **Limited retention:** delete Landing and Bronze after a set period. Simple, but limits how far back a rebuild can go.
  2. **Targeted deletion:** find and rewrite the affected files. Landing stops being strictly immutable.
  3. **Encrypt per person and destroy the key.** Strong, but too complex for this project in my view.
- **Default:** option 2 for erasure requests, with a retention period set per source.
- **Answer:** UK and EU GDPR, operate in India and Japan so include their privacy laws too, option 2 seems best bet

### Q6 Sources

- Which one file source and one database source should we build first?
- Are any databases on-premises or on a private network, needing a gateway?
- For each database: is there a reliable "last modified" column? Are rows ever hard deleted?
- Would Mirroring be acceptable for databases, given that it bypasses Landing? I haven't checked which of your databases it supports.
- **Default:** CSV and Postgres first; both can be tested in Docker.
- **Answer:** CSV and Postgres first; both can be tested in Docker

### Q7 Fabric tenant and Git host

- Do you have a Fabric capacity (which SKU?) and a workspace for the spike?
- Can a service principal or workspace identity be used? It needs a tenant setting that is off by default.
- Is the code on GitHub or Azure DevOps?
- Do you need all four environments from the start?
- **Default:** GitHub; Dev and Prod first, with Test and UAT added as config.
- **Answer:** Fabric capacity is F8 (max) , usually scaled down to F2 generally and paused when not in use, yes GitHub for code, I would like all 4 environments from the start

### Q8 Deletes and schema changes

- When a row disappears from the source, should Silver keep it with a deleted flag, or remove it?
- When a source adds a column, should we load and warn, ignore it, or fail?
- **Default:** keep and flag. Load new columns into Bronze and warn; only add them to Silver once they're in config. Fail when a column is missing or changes type.
- **Answer:** keep and flag. Load new columns into Bronze and warn; only add them to Silver once they're in config. Fail when a column is missing or changes type.

---

## Can wait

### Q9 Who will run and change this?

Will operators need to pause an entity or re-run it without a release? Are the people adding entities comfortable with YAML and pull requests?

- **Default:** yes to YAML and pull requests; re-runs through pipeline parameters.
- **Answer:** yes to YAML and pull requests; re-runs through pipeline parameters

### Q10 Who uses Gold, and how?

Power BI Direct Lake, SQL, other notebooks, or outside systems? Do any need row-level security?

- **Default:** Power BI and SQL, with no row-level security in v1.
- **Answer:** Power BI and SQL, with no row-level security in v1. Would like to add API access in v2

### Q11 Late-arriving dimensions

If a sale arrives before its product, should we load it against an "unknown" row, create a placeholder product, or hold it back?

- **Default:** load against "unknown" and record a warning.
- **Answer:** load against "unknown" and record a warning.

### Q12 Naming

`claude-fabric-01` will become the name of the Python package that everyone imports. Do you want a better one, such as `fabric_framework`?

- **Default:** rename before the first code is written.
- **Answer:** yes a better one, fabric_framework is fine

---

## Follow-ups from your answers

### Q13 When is the capacity running?

While it's paused, scheduled runs can't happen and nobody can query Gold through Fabric.

- What resumes it for the nightly run, and pauses it afterwards?
- Do Power BI and SQL users need Gold during the day? If so, the capacity must be running then.
- Is Prod sharing this capacity with Dev, Test and UAT for good, or only to begin with?
- **Default:** a scheduled job outside Fabric resumes the capacity, starts the run and pauses it at the end. Working-hours access is arranged separately. Prod shares for now.
- **Answer:** this is starting out as a learning project only - I will resume/pause the capacity when we're working on it together (and scale up to F8 if needed)

### Q14 Service principal

Q7 didn't cover this. Can you create a service principal, and have the "Service principals can call Fabric public APIs" tenant setting turned on? `fabric-cicd` deployment (D9) relies on it.

- **Default:** yes. Until it's ready, deploy to Dev with your own sign-in.
- **Answer:** yes I can create service principal , I will need documentation on how to do it in the Azure console though
- **Guide:** [docs/service-principal.md](../docs/service-principal.md)

### Q15 Privacy details

- Does anyone need original values back after masking?
- How long may Landing and Bronze be kept, per source?
- Must data from India or Japan stay in a particular region? If so, one workspace per environment may not be enough.
- Who in your privacy or legal team can check the design? I can build the controls, but I can't confirm they satisfy each country's law.
- **Default:** no originals needed; 13 months' retention; one region. Your privacy team should confirm all three before real data is loaded.
- **Answer:** accept default

### Q16 SCD2 history (D6)

This is the one original decision still marked *Proposed*. Are you happy to keep history in Gold `stg`, accepting slow rebuilds?

With limited retention, history older than Landing **can't be rebuilt**. The SCD2 tables would then need their own backup.

- **Default:** keep it in Gold `stg` and back those tables up.
- **Answer:** keep it in Gold `stg` and back those tables up.

---

## Housekeeping to confirm

- Done: the `dev` branch now exists.
- `CLAUDE.md` refers to `CHANGELOG.MD`. I plan to create `CHANGELOG.md`, the usual spelling, unless you want capitals.
