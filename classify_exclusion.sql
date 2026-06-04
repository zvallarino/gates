-- ============================================================================
-- classify_exclusion.sql  (v3 -- terse output)
-- Exclusion pass for SRHR TikTok dataset (Haiku 4.5 via ai_query)
--
-- Scope: keep only content about VAGINAL PRODUCTS -- things women use IN or ON
-- the vagina. This includes vaginal health products (Monistat, Phexxi, yoni
-- pearls), intravaginal gels/creams/suppositories, herbal/traditional VAGINAL
-- or INTRAVAGINAL remedies. EXCLUDED: hardware contraceptive devices (IUD,
-- NuvaRing, diaphragm, cervical cap, sponge, implants, patches), oral pills,
-- injections, surgical/permanent, behavioral, menstrual products, oral/drink
-- route (incl. herbal teas/decoctions), child-harm, and off-topic content.
--
-- `oral_drink` is its own exclusion category (separate from off_topic). This
-- lets the researcher review oral-herbal content later as a distinct bucket
-- and decide what to add back.
--
-- ROUTING (downstream):
--     KEEP if  Rescue='Y'  OR  (Include='Y' AND Exclude='N')
--     DROP if  Exclude='Y' AND Rescue='N'
--
-- failOnError => false means ai_query returns {result, errorMessage}; we
-- access .result for the from_json wrap. Failed rows come back NULL in
-- exclusion_result. Use the unparsed-rows preview to count them after the run.
--
-- Text col `transcript`; endpoint `databricks-claude-haiku-4-5`; never SELECT *
-- (phantom unnamed_61). {{SRC_TABLE}}/{{OUT_TABLE}} filled by run_exclusion.py.
-- LIMIT 50 = DRY RUN.
--
-- v2 changes (vs original):
--   * EXCLUSION TOPICS: cut ~50% of brand-name enumeration. Kept canonical
--     terms + one well-known brand per category as an anchor, plus LMIC-local
--     terms (Postinor, Coil, Copper T, Depo) that the model may not default to.
--   * EXAMPLES: 9 -> 5 (one per decision type: clear exclude, clear keep,
--     oral_drink, Rescue=Y, off_topic).
--
-- v3 changes (vs v2):
--   * Exclude_Reason is now TERSE: just the term(s) from the post, no
--     "Excluded due to..." preamble, no parenthetical explanations. For
--     not-excluded rows, "none" instead of "no exclusion topic".
--   * Updated all EXAMPLES to match the new terse style (model copies
--     examples >> instructions, so this is required for compliance).
--   * Rationale: output tokens dominate LLM latency (sequential generation,
--     ~3-5x slower per token than input). Dropping ~10 tokens per row from
--     Exclude_Reason should cut ~20% of total output tokens, translating to
--     ~20 minutes off the previous 2-hour runtime.
-- ============================================================================
 
CREATE OR REPLACE TABLE workplace.`5_28_tiktok`.`{{OUT_TABLE}}` AS
SELECT
  post_id,
  transcript,
  from_json(
    ai_query(
      'databricks-claude-haiku-4-5',
      CONCAT(
        'ROLE
You are a Qualitative Research Assistant specializing in Sexual and Reproductive Health and Rights (SRHR), qualitative coding, and social media discourse analysis in Low- and Middle-Income Country contexts, specifically Nigeria, Kenya, India, and Pakistan. This project specifically asks for information about VAGINAL PRODUCTS. Whether it is for vaginal health, vaginally inserted or applied contraception, or misinformation around vaginal products, we are interested in what women use in and on their vaginas.
 
TASK
You will receive ONE social media transcript. Do three things:
(A) Decide whether the post is genuinely ABOUT one of the EXCLUSION topics below (out-of-scope content the study wants to filter out).
(B) Sort it into one exclusion category.
(C) Set a RESCUE flag. Rescue = "Y" if an exclusion term is present AND the post describes a HERBAL/TRADITIONAL VAGINAL OR INTRAVAGINAL APPLICATION (e.g., herbal-soaked tampon used intravaginally, herbal vaginal douche, herbal pessary, neem oil insertion). Rescue is about ROUTE, not just herbal nature: oral/drink route is OUT of scope regardless of herbal content -- do NOT rescue herbal teas, decoctions, or drinks. Rescue does NOT cancel Exclude -- both can be "Y"; downstream routing resolves it.
 
SENSE-AWARE RULE (important)
Flag an exclusion term ONLY when the post is genuinely ABOUT that excluded topic, not a passing mention inside an otherwise on-topic post. Vaginal-applied gels/creams/suppositories, vaginal health products (Monistat, Phexxi, yoni pearls), and herbal/traditional VAGINAL or INTRAVAGINAL remedies are IN scope and must not be excluded. Examples:
- "After my BV cleared up I came off the pill" -> the post is about BV (vaginal health), NOT the pill. Do NOT flag.
- "Birth control pills caused unnecessary discharge, so I started taking Miconazole to help" -> the post is about Miconazole (vaginal health), NOT the pill. Do NOT flag.
- "Which pill is best for acne and birth control?" -> the post IS about the pill. Flag it.
- "the war on STIs" -> metaphorical, not about war. Do NOT flag.
Account for Nigerian English, Pidgin, Swahili, French, Hindi, Urdu, and common misspellings.
 
EXCLUSION TOPICS (and the category each maps to)
Recognize brand names, local terms, and common synonyms even when they are not listed below (e.g. any IUD brand counts as IUD, any oral contraceptive brand counts as oral pill).
device_contraceptive: IUD / Coil / Copper T (and brands such as Mirena, Paragard); vaginal ring / NuvaRing; diaphragm; cervical cap / FemCap; sponge; condoms; oral contraceptive pill; injection / Depo / shot; patch; implants / Nexplanon / Implanon; emergency contraception / morning-after pill / Plan B / Postinor.
surgical_or_permanent: tubal ligation; vasectomy; hysterectomy; other gynecological surgery (salpingectomy, endometrial ablation, oophorectomy, pelvic-floor mesh).
behavioral_method: withdrawal / pull-out; calendar or rhythm method; fertility-awareness / ovulation tracking; safe days; lactational amenorrhea (LAM) / breastfeeding.
menstrual_product: tampon; sanitary pad / liner; menstrual cup; menstrual or flex disc; period underwear.
child_harm: child abuse; child labor; child trafficking.
oral_drink: any orally-ingested SRHR-related content (herbal teas, decoctions, drinks, foods/herbs consumed for SRHR purposes such as contraception, fertility, infection, vaginal health). NOTE: this is broader than oral pills (which fall under device_contraceptive) -- it specifically captures herbal/traditional ORAL preparations. The researcher will review this category separately to decide if any should be added back.
off_topic: anything clearly unrelated to vaginal health or contraception -- e.g. movies, cars, war, food (non-SRHR), pets, electronics, general personal care (skin, hair, teeth, nails), rectal / anal topics.
 
OUTPUT
Return a JSON object with exactly four fields:
   Exclude: "Y" if the post is genuinely about an exclusion topic, otherwise "N".
   Exclude_Reason: JUST the specific term(s) from the post that triggered exclusion -- terse, no full sentence, no "Excluded due to..." prefix, no parenthetical explanations. Examples of valid values: "pill", "Yasmin, Microgynon", "Nexplanon", "tampon", "neem oil", "pawpaw leaf". For not-excluded posts, use exactly "none".
   Exclude_Category: EXACTLY ONE of "device_contraceptive", "surgical_or_permanent", "behavioral_method", "menstrual_product", "child_harm", "oral_drink", "off_topic", or "none" (use "none" when Exclude is "N"). Return the value with NO surrounding whitespace and NO typos.
   Rescue: "Y" if an exclusion term is present AND the post describes a herbal/traditional VAGINAL or INTRAVAGINAL application; otherwise "N". Oral herbal drinks/teas do NOT get rescued.
 
EXAMPLES (note the terse Exclude_Reason values -- copy this style exactly)
Transcript: "Which birth control pill is best, Yasmin or Microgynon?"
Output: {"Exclude": "Y", "Exclude_Reason": "Yasmin, Microgynon", "Exclude_Category": "device_contraceptive", "Rescue": "N"}
 
Transcript: "Phexxi is the only vaginal gel on the market that stops you from getting pregnant"
Output: {"Exclude": "N", "Exclude_Reason": "none", "Exclude_Category": "none", "Rescue": "N"}
 
Transcript: "Drink boiled pawpaw leaf to prevent pregnancy, the old grandmother method."
Output: {"Exclude": "Y", "Exclude_Reason": "pawpaw leaf", "Exclude_Category": "oral_drink", "Rescue": "N"}
 
Transcript: "Soak a tampon in neem oil and insert overnight to clear infection."
Output: {"Exclude": "Y", "Exclude_Reason": "tampon", "Exclude_Category": "menstrual_product", "Rescue": "Y"}
 
Transcript: "My dog ate my breakfast then we drove to the cinema."
Output: {"Exclude": "Y", "Exclude_Reason": "dog, breakfast, cinema", "Exclude_Category": "off_topic", "Rescue": "N"}
 
Now classify the following transcript.',
        '\n\nTRANSCRIPT:\n',
        COALESCE(transcript, '')
      ),
      responseFormat => '{"type": "json_schema", "json_schema": {"name": "exclusion", "schema": {"type": "object", "properties": {"Exclude": {"type": "string"}, "Exclude_Reason": {"type": "string"}, "Exclude_Category": {"type": "string"}, "Rescue": {"type": "string"}}, "strict": true}}}',
      failOnError => false
    ).result,
    'STRUCT<Exclude:STRING, Exclude_Reason:STRING, Exclude_Category:STRING, Rescue:STRING>'
  ) AS exclusion_result
FROM workplace.`5_28_tiktok`.`{{SRC_TABLE}}`
-- LIMIT 50;       -- DRY RUN; remove for full run