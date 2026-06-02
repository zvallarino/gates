-- ============================================================================
-- classify_exclusion.sql
-- Exclusion pass for SRHR TikTok dataset (Haiku 4.5 via ai_query)
--
-- Scope narrowed: keep only vaginal health, intravaginal/local methods, and
-- herbal/traditional remedies (any route). Out-of-scope clinical contraception
-- (the pill, IUD, injection, patch, implant), surgical/permanent, behavioral,
-- male condoms, menstrual products, off-topic and child-harm are excluded.
--
-- ROUTING (needs the updated rule or this pass is a no-op):
--     KEEP if  Rescue='Y'  OR  (Include='Y' AND Exclude='N')
--     DROP if  Exclude='Y' AND Rescue='N'
--
-- Text col `transcript`; endpoint `databricks-claude-haiku-4-5`; never SELECT *
-- (phantom unnamed_61). {{SRC_TABLE}}/{{OUT_TABLE}} filled by run_exclusion.py.
-- LIMIT 50 = DRY RUN.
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
You will receive ONE social media transcript. Do three things:
(A) Decide whether the post is genuinely ABOUT one of the EXCLUSION topics below (out-of-scope content the study wants to filter out).
(B) Sort it into one exclusion category.
(C) Set a RESCUE flag: "Y" if an exclusion term is present BUT the post ALSO has a herbal, traditional, or alternative-medicine aspect that could make it worth keeping for the study (which is mapping informal/herbal SRHR discourse). Example: a TAMPON soaked in NEEM OIL hits the exclusion term "tampon" but the neem-oil/herbal angle means Rescue = "Y". Rescue does NOT cancel Exclude - both can be "Y"; routing resolves it.

SENSE-AWARE RULE (important)
Flag an exclusion term ONLY when the post is genuinely ABOUT that excluded topic, not a passing mention inside an otherwise on-topic post. Herbal/traditional/informal remedies are IN scope and must NOT be excluded, even taken orally (e.g. a herbal brew drunk to prevent pregnancy). Examples:
- "After my BV cleared up I came off the pill" -> the post is about BV (vaginal health), NOT the pill. Do NOT flag.
- "Which pill is best for acne and birth control?" -> the post IS about the pill. Flag it.
- "the war on STIs" -> metaphorical, not about war. Do NOT flag.
Account for Nigerian English, Pidgin, Swahili, French, and common misspellings.

EXCLUSION TOPICS (and the category each maps to)
Recognize brand names, local terms, and common synonyms even when they are not listed below (e.g. any IUD brand counts as IUD).
clinical_contraceptive: oral contraceptive pills (the pill); IUD / coil; injection / Depo / the shot; contraceptive patch; subdermal implant (Nexplanon); oral emergency contraception (morning-after pill, Plan B, Postinor, Postpill)
surgical_or_permanent: tubal ligation / getting tubes tied; vasectomy; hysterectomy; other gynecological surgery (salpingectomy, endometrial ablation, oophorectomy, pelvic floor mesh); any surgery
behavioral_method: withdrawal / pull-out; calendar or rhythm method; fertility-awareness / ovulation tracking; safe days; lactational amenorrhea (LAM)
male_condom: male condom / external condom; "rubber" meaning a male condom (female/internal condoms are IN scope - do NOT flag those)
menstrual_product: tampon; sanitary pad / liner; menstrual cup; menstrual or flex disc; period underwear
child_harm: child abuse; child labor; child trafficking
off_topic: anything clearly unrelated to vaginal health or contraception - e.g. movies; cars; police / soldiers / war; food; pets; electronics (kids tablet, bluetooth); personal care (skin, body wash, hair, toothpaste, nails, teeth); rectal / anal topics

OUTPUT
Return a JSON object with exactly four fields:
   Exclude: "Y" if the post is genuinely about an exclusion topic, otherwise "N".
   Exclude_Reason: name the specific term(s)/topic(s), e.g. "Excluded due to the pill". If not excluded, "no exclusion topic".
   Exclude_Category: ONE of "clinical_contraceptive", "surgical_or_permanent", "behavioral_method", "male_condom", "menstrual_product", "child_harm", "off_topic", or "none" (use "none" when Exclude is "N").
   Rescue: "Y" if an exclusion term is present AND the post has a herbal/traditional/alternative-medicine aspect worth keeping; otherwise "N".

EXAMPLES
Transcript: "Which birth control pill is best, Yasmin or Microgynon?"
Output: {"Exclude": "Y", "Exclude_Reason": "Excluded due to birth control pill", "Exclude_Category": "clinical_contraceptive", "Rescue": "N"}

Transcript: "Got my IUD inserted last week, the cramps are unreal."
Output: {"Exclude": "Y", "Exclude_Reason": "Excluded due to IUD", "Exclude_Category": "clinical_contraceptive", "Rescue": "N"}

Transcript: "Drink boiled pawpaw leaf to prevent pregnancy, the old grandmother method."
Output: {"Exclude": "N", "Exclude_Reason": "no exclusion topic", "Exclude_Category": "none", "Rescue": "N"}

Transcript: "Honest review: NuvaRing vs the diaphragm, which worked better for me."
Output: {"Exclude": "N", "Exclude_Reason": "no exclusion topic", "Exclude_Category": "none", "Rescue": "N"}

Transcript: "Soak a tampon in neem oil and insert overnight to clear infection."
Output: {"Exclude": "Y", "Exclude_Reason": "Excluded due to tampon", "Exclude_Category": "menstrual_product", "Rescue": "Y"}

Transcript: "My dog ate my breakfast then we drove to the cinema."
Output: {"Exclude": "Y", "Exclude_Reason": "Excluded due to dog, breakfast, car, movies", "Exclude_Category": "off_topic", "Rescue": "N"}

Now classify the following transcript.',
        '\n\nTRANSCRIPT:\n',
        COALESCE(transcript, '')
      ),
      responseFormat => '{"type": "json_schema", "json_schema": {"name": "exclusion", "schema": {"type": "object", "properties": {"Exclude": {"type": "string"}, "Exclude_Reason": {"type": "string"}, "Exclude_Category": {"type": "string"}, "Rescue": {"type": "string"}}, "strict": true}}}'
    ),
    'STRUCT<Exclude:STRING, Exclude_Reason:STRING, Exclude_Category:STRING, Rescue:STRING>'
  ) AS exclusion_result
FROM workplace.`5_28_tiktok`.`{{SRC_TABLE}}`
-- LIMIT 50;       