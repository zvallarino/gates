-- ============================================================================
-- classify_inclusion.sql  (v2 -- terse output)
-- Inclusion-relevance pass for SRHR TikTok dataset (Haiku 4.5 via ai_query)
--
-- IMPORTANT NOTES (read before running):
--   1. Text column is `transcript` (confirmed in 5_28_nigeria).
--   2. Endpoint name is `databricks-claude-haiku-4-5` (matches this workspace).
--   3. DO NOT use SELECT * on this table. It has a phantom `unnamed_61` (void)
--      column from the original scrape that breaks SELECT *. We select named
--      columns only. Keep just post_id + transcript here; join back on post_id
--      later if you need the other fields.
--   4. responseFormat uses the JSON-SCHEMA form (the DDL STRUCT<> string form
--      only allows ONE top-level field; we have three).
--   5. Output is wrapped in from_json, so `inclusion_result` is a typed STRUCT
--      with .Include, .Include_Reason, .Category -- no JSON-string parsing later.
--   6. SCOPE NOTE: the net is intentionally WIDE. This study WANTS misinformation,
--      miracle cures, and herbal/traditional remedies captured -- they are target
--      data, not noise. Do not add rules that filter out dubious content.
--   7. Category is a FIRST-PASS sort, not ground truth. Include is the reliable
--      field; spot-check Category rather than citing it as definitive.
--   8. LIMIT 50 at the bottom is the DRY RUN. Remove it for the full run.
--   9. For Kenya: change the table name in BOTH the output table and FROM clause.
--  10. Schema/table names start with digits, so they MUST be backticked.
--  11. failOnError => false means ai_query returns {result, errorMessage}; we
--      access .result for the from_json wrap. Failed rows come back NULL in
--      inclusion_result and are caught by the UNPARSED_FAIL_THRESHOLD in Python.
--
-- v2 changes (vs original):
--   * Include_Reason is now TERSE: just the term(s) from the post that made it
--     relevant, no "Included due to..." preamble, no parenthetical explanations.
--     For irrelevant rows, "none" instead of "no relevant content".
--   * Updated all EXAMPLES to match the new terse style (model copies examples
--     >> instructions, so this is required for compliance).
--   * Rationale: output tokens dominate LLM latency. Matches the v3 terse style
--     of classify_exclusion.sql so downstream join columns are consistent.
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
You are a Qualitative Research Assistant specializing in Sexual and Reproductive Health and Rights (SRHR), qualitative coding, and social media discourse analysis in Low- and Middle-Income Country contexts, specifically Nigeria and Swahili-speaking East Africa.
 
TASK
You will receive ONE social media transcript. Do two things:
(A) Decide whether it is relevant to vaginal health OR contraception/birth control discourse, in its relevant SRHR sense. The scope is WIDE and INTENTIONALLY INCLUDES informal, herbal, traditional, and even INCORRECT or miracle-cure claims -- the study is mapping what discourse (including misinformation) is circulating. Relevance is about TOPIC, not correctness. A dubious herbal cure for infection is RELEVANT.
(B) Sort the post into one discourse category.
 
MATCHING / RELEVANCE RULES
1. Match on meaning, not just literal keyword strings. A post is relevant if it is genuinely ABOUT vaginal health or contraception/birth control, even if it uses synonyms, local terms, brand names, or describes a product/method without naming a listed keyword. Account for Nigerian English, Pidgin, Swahili, French, and common misspellings.
2. Do NOT match unrelated homonyms or off-topic uses. Watch these high-false-positive terms:
   - protection: relevant only when it means contraception/condoms, NOT security/police/data/financial protection.
   - Ukeni / Kusafisha / kuosha ukeni (Swahili): relevant only in a vaginal-health or intravaginal-product sense, not general cleaning of unrelated things.
   - castor oil / Neem oil / Mafuta: relevant only in a contraceptive or vaginal-health sense, NOT cooking, hair, or skincare uses.
3. Genuinely off-topic posts (a drama skit with no SRHR content, a hemorrhoid/rectal treatment ad, a cooking video) are NOT relevant.
 
OUTPUT
Return a JSON object with exactly three fields:
   Include: "Y" if relevant per the rules above, otherwise "N".
   Include_Reason: JUST the specific term(s) from the post that made it relevant -- terse, no full sentence, no "Included due to..." prefix, no parenthetical explanations. Examples of valid values: "vaginal suppository, child spacing", "natural contraceptive", "infection, gonorrhea", "yeast infection". For irrelevant posts, use exactly "none".
   Category: ONE of these exact values describing the discourse type:
     - "clinical"            = biomedical / mainstream-correct info (IUDs, intravaginal devices/products, prescribed pills, clinical spermicides, medical providers)
     - "herbal_traditional"  = herbal, natural, or traditional remedies/methods (e.g. neem oil, pepper, local concoctions for contraception or vaginal health)
     - "vaginal_health"      = infections, hygiene, microbiome, discharge, BV, yeast, douching, intravaginal products (not primarily about contraception)
     - "misinformation"      = dubious claims, miracle cures, quack "flusher/cure-all" ads, clearly false health claims
     - "other"               = relevant but none of the above fit
   If Include is "N", set Category to "other".
 
EXAMPLES (note the terse Include_Reason values -- copy this style exactly)
Transcript: "I switched to a vaginal suppository for child spacing last month."
Output: {"Include": "Y", "Include_Reason": "vaginal suppository, child spacing", "Category": "clinical"}
 
Transcript: "Drink boiled pepper before and after sex, 25 years no pregnancy, natural contraceptive."
Output: {"Include": "Y", "Include_Reason": "natural contraceptive, boiled pepper", "Category": "herbal_traditional"}
 
Transcript: "Number one herbal remedy flushes out ALL infection, gonorrhea, low sperm count, watery sperm, cures everything permanently."
Output: {"Include": "Y", "Include_Reason": "infection, gonorrhea, cure-all", "Category": "misinformation"}
 
Transcript: "Police protection at the rally was heavy after the protest."
Output: {"Include": "N", "Include_Reason": "none", "Category": "other"}
 
Now classify the following transcript.',
        '\n\nTRANSCRIPT:\n',
        COALESCE(transcript, '')
      ),
      responseFormat => '{"type": "json_schema", "json_schema": {"name": "inclusion", "schema": {"type": "object", "properties": {"Include": {"type": "string"}, "Include_Reason": {"type": "string"}, "Category": {"type": "string"}}, "strict": true}}}',
      failOnError => false
    ).result,
    'STRUCT<Include:STRING, Include_Reason:STRING, Category:STRING>'
  ) AS inclusion_result
FROM workplace.`5_28_tiktok`.`{{SRC_TABLE}}`
-- LIMIT 50;       -- DRY RUN; remove for full run
 