# Fluency Engine: An Evidence-Based Review of Efficient Language Acquisition and a Design for a New Kind of Language-Learning App

The literature supports a realistic 1.5–3x per-hour speedup over typical textbook/grammar-first study and roughly 1.1–1.4x over a well-executed Refold-style immersion approach (higher only for speaking and pronunciation outcomes); your 3–10x target is reachable only in calendar time, by combining better per-hour efficiency with substantially more hours actually studied, and your 1.1–2x target over Refold is plausible at the low end but not at 2x for comprehension.

## TL;DR

- **What works (strong evidence):** spaced retrieval (Kim & Webb 2022 meta-analysis, medium-to-large effects), comprehensible input calibrated to ~95–98% known-word coverage (Hu & Nation 2000; Schmitt, Jiang & Grabe 2011), explicit focus-on-form for adults (Norris & Ortega 2000: explicit d = 1.13 vs implicit d = 0.54), corrective feedback that pushes self-repair (Lyster & Saito 2010: prompts > recasts), and high-variability phonetic training (g ≈ 0.92, ~0.71 after publication-bias adjustment). LLM chatbot meta-analyses (2025–2026) cluster at g ≈ 0.5–0.7, but they compare against weak controls and run for short periods.
- **Your speedup targets:** 3–10x over textbooks per hour is not supported; 1.5–3x per hour is defensible, mostly from denser time-on-task, input pitched at the right level, and better scheduling. Calendar-time gains of 3x+ require the app to also raise weekly hours, which engagement can do but no study guarantees. Against Refold, expect ~1.1–1.4x on comprehension (front-loaded in the first ~1,000 hours) and possibly 1.5–2x on speaking/pitch accent, since Refold delays output and feedback.
- **The design and the Claude question:** the app ("Fluency Engine") is built around a token-level knowledge model that drives infinite generated input at the edge of your knowledge, persistent characters you talk to by voice, retrieval disguised as fresh contexts, and phonetic training with synthetic speaker variability. As of November 2026, Anthropic's docs say that when you are signed in with your own Claude plan, the Agent SDK and `claude -p` draw from your subscription limits, and its legal page frames plan limits around "ordinary, individual usage of Claude Code and the Agent SDK" — so a personal, single-user backend is compliant, but offering Claude login to other users is not. Use the subscription for overnight batch content generation and an API key (covered by monthly API credits on Max/Ultra) for real-time voice conversation, at an estimated $0.05–$0.50 per daily session.

## Key Findings

1. **Vocabulary coverage is the master variable for input.** Comprehension rises roughly linearly with known-word coverage and there is no hard threshold, but ~98% coverage is needed for comfortable unassisted reading; at 95% only a minority read adequately. [langtrack](https://blog.langtrack.app/posts/how-many-words-to-understand-a-text/) This makes "the percentage of tokens you know in a text" the single most useful number for both content generation and progress display.
2. **Pure input is not optimal for adults.** Three meta-analyses spanning 15 years find explicit instruction beats implicit instruction, especially for complex forms and on accuracy measures. [atlasruna](https://atlasruna.com/blog/state-of-sla-research/) The best combination is meaning-focused input plus brief, just-in-time explicit attention to form, not a grammar-first syllabus.
3. **Feedback type matters.** Prompts that make the learner self-correct outperform recasts in classroom meta-analytic data. [mcgill](https://escholarship.mcgill.ca/concern/articles/6682x769r) An LLM conversation partner that only "naturally rephrases" your errors is leaving effect on the table.
4. **Memory science is the most reliable lever,** but its marginal gain over an existing Anki habit is small. FSRS predicts recall far better than SM-2, but the practical saving is perhaps 10–25% of review time, not a multiplier. [taalhammer](https://www.taalhammer.com/how-fsrs-works/)
5. **Pronunciation perception is very trainable in adults.** HVPT produces medium-to-large perception gains that transfer partially to production. [cambridge](https://www.cambridge.org/core/journals/studies-in-second-language-acquisition/article/high-variability-phonetic-training-hvpt-a-metaanalysis-of-l2-perceptual-training-studies/6ABB8C1F32D88D53EA8D05A4565E76F6) [researchgate](https://www.researchgate.net/publication/389987357_A_Meta-Analysis_of_Second_Language_Phonetic_Training_Exploring_Overall_Effect_and_Moderating_Factors) Synthetic multi-speaker TTS makes HVPT nearly free to generate for any contrast, including Japanese pitch accent.
6. **Technology evidence is positive but inflated, and immersion methods are unmeasured.** Chatbot, gamification, and CALL meta-analyses report medium effects, with signs of bias and short interventions; no controlled data exist on Refold/AJATT learners, so comparisons to them are reasoned from mechanisms.

---

## Part 1 — Literature Review by Mechanism

Evidence-quality ratings used below:
- **A** — multiple meta-analyses or large RCT literatures with consistent results.
- **B** — at least one meta-analysis, but heterogeneous, short-term, or bias-prone.
- **C** — a handful of experiments, or strong theory with limited direct testing.
- **D** — anecdote, survey, or vendor data.

### 1.1 Input: comprehensible input, coverage, extensive reading and listening

**Krashen's input hypothesis** (comprehensible input is necessary and sufficient) is half right. Necessity of large amounts of comprehensible input is uncontroversial; sufficiency is not, because it is undercut by the explicit-instruction meta-analyses (1.3) and by decades of immersion-school findings showing strong comprehension but persistent grammatical inaccuracy in output. **Rating: necessity A, sufficiency contradicted.**

**Coverage thresholds.** Hu and Nation (2000) found that 95% coverage allowed 35–41% of participants to read with adequate comprehension, and concluded that 98–99% coverage is needed for unassisted reading for pleasure. That conclusion rests on only four coverage points and small groups per level. [lextutor](https://www.lextutor.ca/cover/papers/schmitt_etal_2011.pdf) Schmitt, Jiang, and Grabe (2011), with 661 participants, found a relatively linear relationship between vocabulary known and comprehension, with no threshold; if 70% comprehension is the goal, 98–99% coverage was required. [lextutor](https://www.lextutor.ca/cover/papers/schmitt_etal_2011.pdf) [langtrack](https://blog.langtrack.app/posts/how-many-words-to-understand-a-text/) Nation (2006), in the Canadian Modern Language Review, concludes that "a 8,000 to 9,000 word-family vocabulary is needed for comprehension of written text and a vocabulary of 6,000 to 7,000 for spoken text" (English). A later replication of Hu and Nation reported a positive coverage–comprehension relationship but failed to replicate a sharp 98% threshold. [researchgate](https://www.researchgate.net/publication/375993564_Unknown_Vocabulary_Density_and_Reading_Comprehension_Replicating_Hu_and_Nation_2000) **Rating: A for the monotonic relationship; the specific 98% figure is a reasonable target, not a law.**

**Design implication:** generate and select input at 95–98% coverage; treat 98% as the default for pleasure reading/listening and ~95% for "study" passages with glossing.

**Extensive reading (ER).** Jeon and Day (2016) meta-analyzed 71 samples from 49 studies (5,919 participants) and found small-to-medium effects; the experimental-vs-control effect was d = 0.57, with the largest effect for adults (d = 0.70 vs 0.52 for children and 0.35 for adolescents). [semanticscholar](https://www.semanticscholar.org/paper/The-effectiveness-of-ER-on-reading-proficiency:-A-Jeon-Day/91e92465a118ac02ca67f6c7b043607a044ae53d) [hawaii](https://scholarspace.manoa.hawaii.edu/server/api/core/bitstreams/27bc3bc6-8377-4b79-b63c-0e8d52d915a8/content) A newer meta-analysis of 73 studies reports d = 0.41 overall. [readingcompanion](https://readingcompanion.org/extensive-reading/) A propensity-score reanalysis estimated that a one-semester ER effect on comprehension of d = 0.55 shrinks to about 0.37 after correcting for selection bias. [nih](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7188915/) **Rating: B — real but modest per-study effects, mostly English learners.**

**Incidental vocabulary from input is slow.** Uchihara, Webb, and Yanagisawa (2019) meta-analyzed 45 effect sizes from 26 studies (N = 1,918) and found a medium correlation (r = .34) between number of encounters and incidental learning. [wiley](https://onlinelibrary.wiley.com/doi/abs/10.1111/lang.12343) Primary studies report needing anywhere from 6 to 20+ encounters for a word to be learned. [wordpress](https://adaptivelearninginelt.wordpress.com/2019/09/23/how-often-do-you-need-to-encounter-a-word-before-you-learn-it/) Spaced encounters, visual support, and engagement moderated the effect. [wiley](https://onlinelibrary.wiley.com/doi/abs/10.1111/lang.12343) **Rating: A.** This is the core quantitative argument against "pure immersion is efficient": unaided, a new word may need 10–20 meetings, while explicit retrieval plus context can achieve durable learning in far fewer exposures.

**Captions and subtitles.** Kurokawa, Hein, and Uchihara (2025) meta-analyzed 89 samples from 49 studies and found a medium effect of L2 captions on incidental vocabulary (g = 0.56), smaller than the g = 0.87 in Montero Perez et al.'s 2013 meta-analysis. [wiley](https://onlinelibrary.wiley.com/doi/10.1111/lang.12697) Bilingual subtitles show an advantage for meaning recognition over captions and for meaning recall over L1 subtitles, but are less effective than captions for form recognition. [researchgate](https://www.researchgate.net/publication/386815325_Incidental_Vocabulary_Acquisition_Through_Captioned_Viewing_A_Meta-Analysis) **Rating: B.** Implication: L2 captions by default; bilingual subtitles for beginners and for new-word meaning, faded out as coverage rises.

### 1.2 Interaction, output, noticing, and corrective feedback

- **Interaction hypothesis (Long):** negotiation for meaning makes input comprehensible and draws attention to gaps. It is supported by interaction meta-analyses: Mackey and Goo (2007) pooled 28 interaction studies and reported effects of 0.71 on immediate and 1.09 on delayed posttests, though 64% of the studies were lab-based (figures as reported in secondary sources). **Rating: B.**
- **Output hypothesis (Swain):** producing language forces syntactic processing and "noticing the gap." The theory is plausible and supported by experimental work, though output-only effects are hard to isolate. **Rating: C+.**
- **Noticing hypothesis (Schmidt):** the strong version ("no learning without awareness") is contested; the weak version (attention to form helps) is well supported indirectly by the explicit-instruction literature. **Rating: weak version B.**

**Corrective feedback (CF).** Lyster and Saito (2010) meta-analyzed 15 classroom studies (N = 827). CF had significant, durable effects (between-group d ≈ 0.74), with medium effects for recasts (within-group 0.70) and large effects for prompts (1.14). [researchgate](https://www.researchgate.net/publication/234580927_Oral_Feedback_in_Classroom_SLA_A_Meta-Analysis) [learningdesignalliance](https://wiki.learningdesignalliance.org/claims/corrective-feedback-effect-on-l2-development-is-significant-and-durable/) Prompts were significantly more effective than recasts, and effects were most apparent on free constructed-response measures. Explicit correction could not be distinguished from either. [wiley](https://onlinelibrary.wiley.com/doi/full/10.1002/9781405198431.wbeal1028.pub2) [mcgill](https://escholarship.mcgill.ca/concern/articles/6682x769r) Younger learners benefited more from prompts; older learners benefited similarly from both. [ucl](https://discovery.ucl.ac.uk/id/eprint/10066737/1/Saito%20AAM%20LIA-Lyster%20&%20Saito-2010.pdf) Li (2010), a second, broader CF meta-analysis of 33 studies published in Language Learning, found "a medium overall effect for corrective feedback and the effect was maintained over time" (random-effects d = 0.64). **Rating: A for "CF works"; B for "prompts > recasts."**

**Design implication:** the conversation partner should, by default, give a prompt (clarification request, elicitation, metalinguistic hint) for errors on the learner's current target structures, falling back to a recast if the learner can't self-repair, and keep conversation flowing for out-of-scope errors.

### 1.3 Explicit vs. implicit instruction, focus on form, usage-based learning

- **Norris and Ortega (2000), 49 studies:** focused instruction overall d = 0.96; explicit d = 1.13 vs implicit d = 0.54. [languageplans](https://languageplans.com/pedagogy/why-pop-up-grammar-beats-grammar-units)
- **Spada and Tomita (2010), 41 studies:** explicit instruction outperformed implicit for both simple and complex features, with the largest effect for explicit instruction of complex forms (d = 0.88), including on free-production measures. [scribd](https://www.scribd.com/doc/309585941/spada-et-al-2010-language-learning) [learningdesignalliance](https://wiki.learningdesignalliance.org/claims/explicit-l2-grammar-instruction-superior-to-implicit/)
- **Goo et al. (2015), 34 studies:** explicit instruction remained superior, with medium differences on free production (g = 0.454) and constrained production (g = 0.584). [cambridge](https://www.cambridge.org/core/journals/bilingualism-language-and-cognition/article/interface-of-explicit-and-implicit-secondlanguage-knowledge-a-longitudinal-study/CB881D3923492994288747C08FAE0BAD) [learningdesignalliance](https://wiki.learningdesignalliance.org/claims/explicit-l2-grammar-instruction-superior-to-implicit/)

A known limitation is that many outcome measures favor explicit knowledge (e.g., grammaticality judgments with time to reflect), so the advantage on spontaneous, implicit knowledge is probably smaller. **Rating: A for the direction; B for the magnitude on spontaneous use.**

**Processing instruction (VanPatten)** — structured input tasks that force learners to process form for meaning — has a meaningful experimental literature, but it is mostly short-term and on a narrow set of structures. **Rating: B–/C.**

**Usage-based, statistical learning, construction grammar (N. Ellis, Tomasello)** argue that grammar emerges from frequency-weighted exposure to constructions, and that chunks and formulaic sequences are learned and processed as units. The evidence that formulaic sequences are processed faster and contribute to perceived fluency is solid. **Rating: B.** Design implication: track multiword constructions (e.g., 〜わけにはいかない, ことになっている) as first-class knowledge items, not just single words.

### 1.4 Memory science: spacing, retrieval, scheduling, context

**Spacing.** Kim and Webb (2022) meta-analyzed 98 effect sizes from 48 experiments (3,411 L2 learners). Spacing had a medium-to-large effect (about g = 0.58 immediately and g = 0.80 on delayed retention). [researchgate](https://www.researchgate.net/publication/358406370_The_Effects_of_Spaced_Practice_on_Second_Language_Learning_A_Meta-Analysis) [techtranslab](https://blog.techtranslab.com/en/retrieval-practice-language-learning) Shorter spacing matched longer spacing on immediate tests but lost on delayed tests, and equal vs expanding schedules were statistically equivalent. [grammardots](https://grammardots.com/en/blog/spaced-repetition-language-learning-research) In the broader literature, Cepeda et al.'s (2006) Psychological Bulletin review of 839 assessments from 317 experiments found that "only 12 of 271 comparisons of massed and spaced performance showed no effect or a negative" effect of spacing. **Rating: A.**

**Retrieval practice / testing effect.** This is robust across domains (Roediger & Karpicke; Karpicke & Roediger 2008 on vocabulary), but no single meta-analysis isolates the effect size for L2 vocabulary alone, so its magnitude in L2 is less pinned down than its direction. [techtranslab](https://blog.techtranslab.com/en/retrieval-practice-language-learning) **Rating: A for direction.**

**Scheduling algorithms.** In the open-spaced-repetition benchmark (the August 2025 table, the last to list SM-2), FSRS-6 had a log loss of 0.346 vs 0.722 for SM-2. [taalhammer](https://www.taalhammer.com/how-fsrs-works/) FSRS-6 beats SM-2 on log loss in about 99.6% of collections. [mindomax](https://www.mindomax.com/fsrs-vs-sm2-spaced-repetition-algorithm) Caveats: SM-2 was never designed to output probabilities, so part of its poor log loss reflects that conversion, and the benchmark is maintained by the FSRS developers. On AUC, which avoids the conversion problem, SM-2 also comes last. [taalhammer](https://www.taalhammer.com/how-fsrs-works/) [mindomax](https://www.mindomax.com/spaced-repetition-algorithms) One app vendor's own data estimated FSRS needs about 0.87x the reviews of SM-2 at equal retention; others claim 20–30% fewer reviews, from simulation. [taalhammer](https://www.taalhammer.com/how-fsrs-works/) [chessatlas](https://chessatlas.net/blog/spaced-repetition-training/spaced-repetition-for-chess-openings-complete-fsrs-guide) Duolingo's half-life regression (Settles & Meeder 2016) is an earlier example of the same idea: fit a per-item, per-learner forgetting model from logs. **Rating: A for better prediction; B for size of real-world time savings.**

**Other memory effects relevant to design:**
- Interleaving (benefits for discrimination between confusable items): **B**.
- The generation effect: **A** in general memory research.
- Context diversity, meaning words met in varied contexts, which aids generalization and meaning abstraction in some studies: **C+**.
- Sentence vs isolated-word learning, which shows mixed results — isolated pairs are faster for form–meaning mapping; sentences help collocation and use: **B–**.
- The keyword mnemonic, with strong short-term effects but weaker long-term ones, and poorly suited to non-concrete words: **B** (from background knowledge; not re-verified here).

### 1.5 Pronunciation and listening

**HVPT.** Uchihara et al.'s (2025) meta-analysis (Studies in Second Language Acquisition) reports:
- Within-participant perception gains of g = 0.92 (k = 96), dropping to g = 0.71 after publication-bias adjustment. [cambridge](https://www.cambridge.org/core/journals/studies-in-second-language-acquisition/article/high-variability-phonetic-training-hvpt-a-metaanalysis-of-l2-perceptual-training-studies/6ABB8C1F32D88D53EA8D05A4565E76F6)
- Between-participant g = 0.67. [cambridge](https://www.cambridge.org/core/journals/studies-in-second-language-acquisition/article/high-variability-phonetic-training-hvpt-a-metaanalysis-of-l2-perceptual-training-studies/6ABB8C1F32D88D53EA8D05A4565E76F6)
- Retention at delayed posttest g = 0.98 (adjusted g = 0.73). [cambridge](https://www.cambridge.org/core/journals/studies-in-second-language-acquisition/article/high-variability-phonetic-training-hvpt-a-metaanalysis-of-l2-perceptual-training-studies/6ABB8C1F32D88D53EA8D05A4565E76F6)

Sakai and Moorman (2018) found perception training improves perception (d = 0.92) with a smaller transfer to production (d = 0.54). [researchgate](https://www.researchgate.net/publication/389987357_A_Meta-Analysis_of_Second_Language_Phonetic_Training_Exploring_Overall_Effect_and_Moderating_Factors) Transfer to production is larger when phonetic information is given explicitly. [researchgate](https://www.researchgate.net/publication/384135101_Does_perceptual_high_variability_phonetic_training_improve_L2_speech_production_A_meta-analysis_of_perception-production_connection) **Rating: A for perception; B for production transfer.**

**Shadowing** has a modest, mostly Japanese-context literature showing gains in listening and prosody, but designs are often weak. **Rating: C+.** **ASR-based pronunciation feedback** shows positive but heterogeneous results. A specific problem is that general ASR is trained to recover intended words, so it "forgives" learner errors; phone-level scoring (goodness of pronunciation) or forced alignment is needed. [livelingo](https://www.livelingo.io/guides/speak-japanese-app) **Rating: C+.**

**Age.** Adults are faster initial learners. Native-like phonology and morphosyntax become rare with later age of acquisition, but high functional proficiency is attainable. **Rating: A for age effects on ultimate attainment.**

### 1.6 Fluency and task-based learning

- **Nation's four strands:** a balance of meaning-focused input, meaning-focused output, language-focused learning, and fluency development, roughly 25% each. This is a design heuristic, not a tested prescription. **Rating: C (principle), widely endorsed.**
- **4/3/2 technique:** retelling the same content in 4, then 3, then 2 minutes increases speech rate and reduces pauses within the task, with some transfer. **Rating: B–/C.**
- **Skill acquisition theory (DeKeyser):** explicit declarative knowledge becomes proceduralized and then automatized through deliberate, meaningful practice. This explains why explicit knowledge plus extensive practice outperforms either alone. **Rating: B (theory with good indirect support).**
- **TBLT:** Bryfonski and McKay's (2019) meta-analysis of 52 studies in Language Teaching Research reported "an overall positive and strong effect (d = 0.93)" of task-based programs, though a reanalysis by Xuan, Cheung, and Liu found "a more modest effect ... (g = 0.61)." **Rating: B.**

### 1.7 Motivation, engagement, gamification, anxiety, habits

**Self-determination theory** (autonomy, competence, relatedness) predicts sustained intrinsic engagement and has strong general support. **Rating: A in general education; B in L2.** **Dörnyei's L2 Motivational Self System**, built around the "ideal L2 self," correlates robustly with intended effort, but much less with measured achievement. **Rating: B for effort, C for achievement.**

**Gamification.** Sailer and Homner's (2020) meta-analysis found small effects on cognitive (g = .49), motivational (g = .36), and behavioral (g = .25) outcomes. [semanticscholar](https://www.semanticscholar.org/paper/The-Gamification-of-Learning:-a-Meta-analysis-Sailer-Homner/be6769b967370c9852210e2fb7a34e499902f814) A Korea-specific meta-analysis of English learning reported g = 0.517 (11 cases, 610 participants); theses showed g = 0.799 vs g = 0.298 for journal articles. [repec](https://ideas.repec.org/a/gam/jsusta/v15y2023i14p11325-d1198713.html) **Rating: B–.** Effects are short-term and design-dependent; streak mechanics optimize for app opens, not learning, and there is no good evidence that loss-aversion streaks improve proficiency.

**Foreign language anxiety** correlates negatively with performance, and **willingness to communicate** predicts actual L2 use. Low-stakes rehearsal with an AI before speaking to humans is a plausible anxiety reducer. **Rating: B for correlations, C for the AI-rehearsal mechanism.** **Habit formation:** automaticity of a daily behaviour develops over weeks to months with stable cues; implementation intentions robustly improve follow-through. **Rating: A (general psychology).**

### 1.8 Individual differences

Aptitude (MLAT, LLAMA) predicts learning rate, especially under explicit instruction, with moderate correlations; aptitude-treatment interaction findings replicate inconsistently. **Rating: B for aptitude predicting rate; C for tailoring by aptitude profile.** The practical implication is to adapt to *observed* learning rates per item type (via the knowledge model) rather than to aptitude test scores.

### 1.9 Placement, adaptive testing, knowledge tracing

- **Computerized adaptive testing with item response theory (IRT/CAT):** mature psychometrics; it reaches a given measurement precision with roughly half the items of fixed-form tests. **Rating: A.**
- **Vocabulary size tests (VST, the Vocabulary Levels Test, LexTALE-style yes/no tests with pseudo-words):** these estimate size quickly. Yes/no formats need pseudo-word correction for guessing. Vocabulary size correlates strongly with reading and listening proficiency. **Rating: A.**
- **Knowledge tracing:** Bayesian knowledge tracing (BKT), deep knowledge tracing (DKT), and newer transformer variants predict item-level correctness. Gains of deep models over well-tuned simpler models are often small. **Rating: B.**

### 1.10 Technology evidence

**Intelligent tutoring systems.** VanLehn (2011) found human tutoring at d = 0.79 (not Bloom's d = 2.0) and step-based ITS at d = 0.76, nearly as effective. [ed](https://eric.ed.gov/?id=EJ946764) [google](https://scholar.google.com/scholar_lookup?title=The+relative+effectiveness+of+human+tutoring%2C+intelligent+tutoring+systems%2C+and+other+tutoring+systems&amp=&author=K+VanLehn&amp=&publication_year=2011&amp=&journal=Educ+Psychol&amp=&pages=197-221&amp=&doi=10.1080%2F00461520.2011.611369) Ma et al. (2014) found no significant difference between ITS and individual human tutoring (g = −0.11). These are mostly STEM results. [apa](https://www.apa.org/pubs/journals/features/edu-a0037123.pdf) **Rating: A in STEM; extrapolation to language is C.**

**Chatbots and LLMs (2023–2026):**
- Wang et al. (2025, Review of Educational Research): g = 0.484 across 70 effect sizes from 28 studies. [sagepub](https://journals.sagepub.com/doi/abs/10.3102/00346543241255621)
- Lyu et al. (2025): g = 0.608 across 31 studies and 41 effect sizes, moderated by whether generative AI was involved and by the comparison group. [wiley](https://onlinelibrary.wiley.com/doi/full/10.1111/ijal.12668)
- A generative-AI-specific meta-analysis: ES = 0.576 (95% CI 0.385–0.768). [researchgate](https://www.researchgate.net/publication/392943573_Can_Generative_AI_Chatbots_Promote_Second_Language_Acquisition_A_Meta-Analysis)
- A 2026 multilevel meta-analysis of speech-enabled LLM chatbots: 0.68 overall (19 studies, N = 2,643). [doi](https://doi.org/10.1515/iral-2026-0172)

Caveats: short interventions (effects larger for interventions of a week or less in one meta-analysis), novelty effects, weak "traditional learning" controls, and few delayed posttests. [edcircuit](https://edcircuit.com/how-ai-is-revolutionizing-foreign-language-learning/) **Rating: B–.**

**Duolingo.** Jiang et al. (2021) found Spanish learners who finished the beginning course (median 125 hours) reached ACTFL Intermediate Low in reading and Novice High in listening; French learners (median 99 hours) approached Intermediate Mid in reading. [amazonaws](http://duolingo-papers.s3.amazonaws.com/reports/duolingo-efficacy-whitepaper.pdf) Most authors were Duolingo-affiliated, learners were self-selected completers, and speaking wasn't assessed in that paper. [dailyhabitai](https://dailyhabitai.com/guides/is-duolingo-enough-to-learn-a-language/) **Rating: D–C.** Listening consistently lagged reading — a recurring weakness of text-centric apps. [amazonaws](https://duolingo-papers.s3.amazonaws.com/reports/Duolingo_whitepaper_language_read_listen_2021.pdf)

**Anki/SRS outcomes:** strong lab evidence for spaced retrieval, but few controlled studies of long-term Anki use on proficiency. **Rating: C for the "Anki → fluency" pipeline specifically.**

### 1.11 Learning-rate benchmarks

**FSI:** Category I languages (Spanish, French, etc.) take 24–30 weeks, historically listed as 600–750 class hours; Japanese, Mandarin, Cantonese, Korean, and Arabic take 88 weeks, about 2,200 class hours, to professional working proficiency (ILR 3). [hourstolearnalanguage](https://hourstolearnalanguage.com/hardest-languages-to-learn/) [languagetools](https://languagetools.directory/blog/hardest-languages-to-learn/) The State Department page has revised Category I hours (some sources now list 552–690). [kanamastery](https://kanamastery.com/blog/is-japanese-hard-to-learn) [langtrack](https://blog.langtrack.app/posts/fsi-language-difficulty-categories/) FSI students are adults in full-time intensive training with small classes and heavy homework, so these numbers represent *instructed classroom hours*, not total effort, and are not typical textbook self-study. [fluentcards](https://fluentcards.org/blog/fsi-language-difficulty-how-long-to-learn/) For Japanese, FSI budgets roughly the second year in-country. [languagetools](https://languagetools.directory/blog/hardest-languages-to-learn/)

**Refold/AJATT/self-immersion and polyglot case studies:** there is no controlled or systematically surveyed outcome data I could locate; reported trajectories are self-reports with severe survivorship bias. **Rating: D.**

### 1.12 Frontier mechanisms (honest evaluation)

| Mechanism | Evidence | Verdict for design |
|---|---|---|
| Generated graded input at controlled coverage | Coverage research (A) + LLM generation (untested at scale) | **Core feature**; mechanism is strong, implementation novel |
| Diglot weave / progressive L1→L2 substitution | Few studies; mostly small, short-term | **Experimental beginner on-ramp only**; A/B test it |
| Bilingual / adaptive subtitles | B (Kurokawa et al. 2025; bilingual subtitle studies) | Use, with fading |
| Synthetic multi-talker audio for HVPT | HVPT A; synthetic voices untested vs human talkers | **Core feature**; validate synthetic variability |
| Speed manipulation (time-compressed listening) | C | Use as a *measured* listening threshold and gentle ladder |
| Sleep-dependent consolidation | A for sleep helping memory generally | Schedule new items before sleep |
| Targeted memory reactivation (cues during sleep) | Lab-only, small effects, home use unproven | **Do not ship**; possible research toggle |
| Gesture/enactment effect | B in lab vocabulary studies | Light use for beginners (act-out prompts) |
| Emotional salience and narrative | B general memory; C in L2 | Use narrative as an engagement engine |
| VR, camera/AR labeling | B–/C; novelty-heavy, mostly concrete nouns | Out of scope; replace with "capture" of real text |

---

## Part 2 — Realistic Speedup Analysis

### What we are comparing

- **Textbook/grammar-first:** a typical university course or self-study with a textbook — explicit grammar sequences, small reading volumes, limited listening, little individualized feedback. Effective L2 processing time per hour is often low: in classrooms, much time goes to L1 explanation, waiting, and other students.
- **Refold-style immersion:** high volumes of native content, early Anki "sentence mining," minimal grammar study, delayed output. This is efficient for comprehension once the learner can follow native input, but inefficient early (low coverage means little comprehensible input) and weak on output accuracy and pronunciation feedback.

### Mechanism-by-mechanism multiplier estimates (per hour of study)

These are my reasoned estimates, combining the effect sizes above with plausible time-allocation differences. They are not measured outcomes. Mechanisms overlap, so the combined estimate is deliberately smaller than the product.

| Mechanism | vs textbook-first | vs Refold | Basis |
|---|---|---|---|
| Time-on-task density (minutes spent actually processing L2) | 1.3–1.8x | 1.0–1.1x | Classroom overhead vs app; Refold already dense |
| Input calibrated to 95–98% coverage, interest-matched | 1.2–1.5x | 1.1–1.4x early, ~1.0 late | Coverage research; incidental learning needs 6–20+ encounters |
| Spaced retrieval with FSRS, words in fresh contexts | 1.1–1.3x | 1.02–1.1x | Kim & Webb; FSRS saves ~10–25% of reviews over SM-2 |
| Just-in-time explicit focus on form | ~1.0x (textbooks already explicit) | 1.05–1.2x | Norris & Ortega; Spada & Tomita |
| Prompt-based CF on spoken/written output | 1.1–1.3x | 1.2–1.5x on speaking | Lyster & Saito |
| HVPT + pitch-accent training | small overall, large for the sub-skill | same | Uchihara et al. 2025 |
| Fluency practice (4/3/2, time pressure) | 1.05–1.15x on speaking | 1.1–1.2x on speaking | B–/C evidence |

**Combined per-hour estimate:**
- **vs textbook-first:** ~1.5–3x on comprehension-driven proficiency (central estimate ~2x).
- **vs Refold:** ~1.1–1.4x on comprehension (central ~1.2x, concentrated in the first ~500–1,000 hours, when Refold learners grind through content that is too hard). On speaking accuracy, fluency, and pitch accent, ~1.3–2x, because Refold systematically postpones those.

**Calendar time.** If engagement raises your weekly hours (e.g., from 5 to 10 hours/week), then calendar-time gains multiply: a 2x per-hour advantage × 2x hours ≈ 4x faster in months-to-goal versus a 5-hours/week textbook learner. That is the only honest route to the "3–10x" figure. The upper end (10x) would require both a weak baseline and a large increase in hours; I would not plan around it.

**Where the literature undercuts the targets:**
- No study shows any method achieving 3x+ per-hour gains over competent instruction on standardized proficiency.
- Comprehension at advanced levels is bottlenecked by sheer exposure to the long tail of vocabulary (the 8,000–9,000+ families needed for 98% coverage), which no method can compress dramatically. [researchgate](https://www.researchgate.net/publication/229863977_The_Percentage_of_Words_Known_in_a_Text_and_Reading_Comprehension) Retrieval practice can make each word cheaper, but you still need to meet them.

**Japanese worked example (you, at ~N2).** At N2 you likely know roughly 5,000–7,000 words (a rough estimate for N2-level learners) and can follow structured content with effort. The remaining gap to comfortable native media is mostly (a) low-frequency vocabulary and kanji compounds, (b) listening speed and colloquial reduction, and (c) spoken production and pitch accent. A design that pre-calibrates content to your knowledge and drills the long tail in context should help most with (a) and (b) in the next 500–1,000 hours; (c) is where the biggest *relative* gain over Refold-style study lies.

---

## Part 3 — The App Concept: "Fluency Engine"

### Core idea

Instead of a course with lessons, Fluency Engine is a **personal language world rendered at the exact edge of your knowledge.** A token-level model of what you know (every lexeme, kanji, construction, and sound contrast, each with a probability and a memory state) drives every piece of content the app generates or selects. Everything you read, hear, and say updates that model, and the model decides what appears next. It has no lesson tree, no streak-loss punishment, no gems or leaderboards, and no single CEFR badge as the primary progress signal.

### Six modalities (and why each is evidence-based)

**1. Edge Stream — infinite input at your coverage frontier.** Stories, articles, dialogues, and podcasts are generated or selected so that 95–98% of tokens are known, with 1–3 target items deliberately woven in several times each, in varied contexts. Topics come from your interests and goal domains (for you: economics, CS, rationalist-style argument). Audio comes first, then text, with tap-to-gloss.
- *Why:* coverage research (A), incidental vocabulary needs repeated encounters (A), interest drives volume (B).
- *Difference from Refold:* you never waste hours at 85% coverage; graded readers are pitched to a level band, while Edge Stream is pitched to you.

**2. The Cast — persistent characters with memory.** A small set of characters (a Kansai-dialect ramen-shop owner, a formal senior colleague who speaks keigo, a sardonic economics grad student) live persistent storylines. They text you, leave voice messages, and call you. They remember what you told them. Plot advances only through your comprehension and responses. Conversations are task-based (negotiate a deadline, explain a model, apologize properly). Feedback uses prompts first, recasts second, and focuses on your current target structures.
- *Why:* interaction hypothesis (B), TBLT (B), prompts > recasts (B), narrative and emotional salience (B–C), relatedness in SDT (A/B), anxiety reduction through private rehearsal (C).
- *Difference from "LLM chatbot":* characters have registers, goals, and continuity, and the feedback policy is research-driven rather than "be helpful."

**3. Echo — retrieval disguised as new meetings.** FSRS schedules every item, but a review is never the same card twice. Each review renders the item in a fresh generated sentence or micro-scene, sometimes receptive (understand it in audio), sometimes productive (say it, given a situation). Your Anki history imports directly into FSRS states.
- *Why:* spacing (A), retrieval (A), context diversity (C+), and FSRS's better prediction (A).

**4. Ear Gym — HVPT with synthetic speakers.** Minimal-pair and pitch-accent identification drills (箸/橋/端, 雨/飴, devoiced vowels, long vs short vowels, geminates) across many synthetic voices, speeds, and contexts, with immediate feedback. There is also a listening speed ladder: the app finds the speech rate (mora/second) at which your comprehension drops below threshold, and nudges it upward.
- *Why:* HVPT (A for perception), and explicit phonetic information helps production transfer (B).

**5. Forge — fluency under time pressure.** 4/3/2 retellings of the day's Edge Stream story, recorded. Speech rate, mean length of run, and pause patterns are measured and displayed. Shadowing of character lines is shown with a pitch-contour overlay against the target accent pattern.
- *Why:* four strands (C), 4/3/2 (B–/C), skill acquisition theory (B).

**6. Capture — your real life becomes curriculum.** Photograph a sign, a manga page, or a lecture slide, or share text from your browser. The app OCRs and analyzes it, tells you your coverage of it, and mines unknown items into the model with that real context attached.
- *Why:* authentic, personally relevant input (B), and it ties the app to the real world without gimmicky AR labeling.

**Beginner-only on-ramp: Metamorphosis.** For absolute beginners, a story you already love (or a summary of it) is retold with progressively more target language — first high-frequency function words and nouns, then whole clauses, then full L2 with bilingual subtitles that fade. This is the one feature built on weak evidence (diglot weave has few rigorous studies), so it is shipped as an A/B-tested experiment, used only in the first ~50–100 hours, and replaced by Edge Stream as soon as coverage allows.

---

## Part 4 — Detailed User Flow and Session Design

### Step 1: Language and rough level

The user picks a language and a self-reported level, from "never studied" through "can follow native TV with effort." The self-report is used only as the prior for the adaptive test.

### Step 2: Adaptive placement (10–15 minutes)

**Psychometric approach:**

1. **Vocabulary-size CAT (4–6 min).** A yes/no test with ~20% pseudo-words (LexTALE-style) to correct for guessing, plus a small number of meaning-recall checks to validate "yes" claims. Items are drawn from frequency bands. A one-parameter (Rasch) or two-parameter IRT model estimates ability θ; the next item is chosen to maximize information at the current θ estimate, and the test stops when the standard error falls below a threshold. For Japanese, words and kanji readings are tested separately, since kanji knowledge diverges from spoken vocabulary.
2. **Construction probes (2–3 min).** Short items for grammar points (e.g., JLPT-tagged constructions), selected adaptively by level.
3. **Listening probe (2–3 min).** The same short passages at increasing speech rates estimate the speed threshold and listening comprehension separately from reading.
4. **Production probe (2 min, optional for beginners).** A 60-second spoken description of a picture or a personal topic. ASR plus a phone-level aligner and a Claude rubric produce estimates of fluency (speech rate, pauses), accuracy (error tags), and lexical range.

**Building a fine-grained knowledge model, not a band.** After the test, every lexeme w in the dictionary gets a prior probability of being known:

P(know w) = σ(a · (θ − b_w))

Here b_w is a difficulty estimated from log frequency rank plus features (for Japanese: kanji count and grade, loanword status, domain), and a is a discrimination parameter. Tested items get direct posteriors. Items imported from Anki get FSRS memory states from their review logs. As you use the app, every exposure, gloss tap, review, and utterance updates per-item states. Receptive and productive knowledge are tracked separately for each item, so the model can say "you recognize 経済政策 but don't produce it."

### Step 3: Ingestion of history, interests, and goals

| Source | What the app extracts | How it shapes the model and content |
|---|---|---|
| Anki .apkg (with review logs) | Items + full review history | Direct FSRS states for thousands of items; strongest single prior |
| WaniKani / Bunpro / jpdb / Migaku exports | Kanji, grammar, vocab states | Priors on kanji and constructions |
| Claude memory export / chat history | Interests, profession, any L2 text you wrote | Topic model for generation; error profile from your past L2 writing |
| Reading/viewing history (Kindle highlights, watch history) | Genres, specific works | Target-media coverage goals ("watch Frieren unsubtitled") |
| Stated goals | Exam (e.g., JLPT N1, with date), domain (economics), register needs (keigo for work) | Domain lexicon prioritized; exam-format practice weighted near test date |

### Step 4: Daily sessions

**Default intermediate session (~45 minutes, flexible from 15 to 90):**

| Block | Minutes | Content | Strand |
|---|---|---|---|
| Opening message | 1–2 | A Cast character messages you, referencing yesterday's events | Input/relatedness |
| Ear Gym | 5 | HVPT minimal pairs/pitch; one speed-ladder step | Language-focused |
| Edge Stream episode | 15–20 | Audio-first story/article at 96–98% coverage, 6–12 new items woven in | Meaning-focused input |
| Echo | 8–10 | FSRS-due items, rendered in fresh contexts; mix of receptive and productive | Language-focused (retrieval) |
| Cast call | 8–10 | Voice conversation task with prompts-first CF on target structures; 1–2 just-in-time grammar notes, max 60 seconds each | Meaning-focused output |
| Forge | 3–5 | 4/3/2 retell of today's episode, or shadowing with pitch overlay | Fluency |
| Close | 1 | Honest deltas: words gained, coverage change, speed threshold | Competence feedback |

**Beginner session (~25–30 minutes):** Ear Gym covering the sound system and kana; Metamorphosis or picture-supported audio stories at very high coverage; Echo on the first 500–1,000 words; short scripted Cast interactions with heavy support; act-it-out prompts (enactment effect).

**Adaptation rules:** if Echo retention falls below target (e.g., 85%), reduce new items; if Edge Stream comprehension checks fall, raise coverage; if speaking errors cluster on one construction, schedule a just-in-time explanation plus targeted Cast tasks that elicit it; if you consistently skip a block, the app asks why and offers alternatives rather than nagging.

**Motivation design (SDT-based, not streak-based):** autonomy (choose storylines, topics, and session length); competence (visible, real progress, with difficulty pitched so success rates sit around 80–90%); relatedness (persistent characters, and optional export of Forge recordings to a human tutor); habit (an implementation-intention setup and a weekly-hours target rather than a daily streak, with no penalty for missed days).

### Step 5: Honest progress display

- **Estimated vocabulary size** (receptive and productive), with a 90% interval, not a point estimate.
- **Coverage of your target media:** "You know 96.4% of tokens in *Frieren* vol. 1 (98% target: ~420 more words, mostly these)."
- **Listening speed threshold:** mora/second at 80% comprehension, tracked weekly.
- **Projected hours to goal**, based on your measured learning rate, displayed as a range and updated weekly. It is explicitly labeled as a projection, with its historical accuracy shown once you have data.
- **Periodic validation:** every ~4 weeks, a short re-run of the placement CAT with fresh items, so in-app metrics are checked against an independent measure (guards against Goodhart).

---

## Part 5 — Technical Architecture

### 5.1 Claude integration and the "plan usage limits" question (November 2026)

**What changed in 2026:**
- Around February 19–20: Anthropic's legal page stated that using subscription OAuth tokens "in any other product, tool, or service — including the Agent SDK — is not permitted." [theregister](https://www.theregister.com/software/2026/02/20/anthropic-clarifies-ban-on-third-party-tool-access-to-claude/5014546)
- May: Anthropic announced a separate Agent SDK credit (Pro $20, Max 5x $100, Max 20x $200) effective June 15. [techsy](https://techsy.io/en/blog/claude-agent-sdk-credit) [techtimes](https://www.techtimes.com/articles/317625/20260602/anthropic-ends-subscription-subsidy-agents-june-15-credit-pool-replaces-flat-rate-access.htm)
- June 15: Anthropic paused that change, stating "Claude Agent SDK, claude -p, and third-party app usage still draw from your subscription limits." [claude](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan)
- October 7: the support article was updated to say Max, Ultra, and Team plans include monthly API credits, and that "when you're signed in with your Claude plan, the Claude Agent SDK and claude -p still draw from your subscription limits." [claude](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan)

**Current official position (as fetched November 25, 2026):**
- The Claude Code legal page says advertised Pro and Max usage limits "assume ordinary, individual usage of Claude Code and the Agent SDK." [claude](https://code.claude.com/docs/en/legal-and-compliance)
- It says OAuth authentication is "designed to support ordinary use of Claude Code and other native Anthropic applications." [claude](https://code.claude.com/docs/en/legal-and-compliance)
- It says developers building products or services, "including those using the Agent SDK, should use API key authentication," and that Anthropic does not permit third-party developers to offer Claude.ai login or "route requests through Free, Pro, or Max plan credentials on behalf of their users." [claude](https://code.claude.com/docs/en/legal-and-compliance)
- The Agent SDK overview says "Unless previously approved, Anthropic does not allow third party developers to offer claude.ai login or rate limits for their products." [claude](https://code.claude.com/docs/en/agent-sdk/overview)
- The earlier "including the Agent SDK — is not permitted" sentence has been removed. [autonomee](https://autonomee.ai/blog/claude-code-terms-of-service-explained/)
- Monthly API credits ($100 on Max, $200 on Ultra) cover the API and Agent SDK when used with an API key; Pro and Enterprise plans are not eligible. [claude](https://support.claude.com/en/articles/17154008-monthly-api-credits-for-max-ultra-and-team-plans) [aicatchup](https://aicatchup.com/news/claude-agent-sdk-monthly-credit-paid-plans)

**Plain answer:**
- Running the Agent SDK or `claude -p` on your own machine, signed in with your own subscription, for your own personal app, is currently within the stated policy and draws from your plan limits. [munderdiffl](https://munderdiffl.in/blog/what-is-claude-agent-sdk/) [claude](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan)
- Building this into an app that other people sign into with their Claude accounts is not allowed without approval. [claude](https://code.claude.com/docs/en/agent-sdk/overview)
- The policy has changed four or five times this year, and enforcement can occur "without prior notice," so architect for a one-line switch to API keys. [claude](https://code.claude.com/docs/en/legal-and-compliance)
- There's also a practical limitation: subscription limits are shared with your Claude Code work, and the Agent SDK spawns the Claude Code runtime, which adds latency unsuitable for real-time voice. [claude](https://code.claude.com/docs/en/agent-sdk/overview)

**Recommended compliant architecture:**

```
Android app (Kotlin/Compose, Room DB, local FSRS, offline content cache)
        │  HTTPS over Tailscale
        ▼
Home server on Pop!_OS (Python, FastAPI)
  ├─ Batch generator: Claude Agent SDK, signed in with YOUR plan
  │     overnight: next 2–3 days of Edge Stream episodes, Echo contexts,
  │     Cast storyline beats, weekly learner-model review
  ├─ Realtime service: Messages API with API key
  │     (draws on Max/Ultra monthly API credits if you have them;
  │      otherwise pay-as-you-go)  → Cast calls, live glossing
  ├─ NLP: tokenizer/morph analysis (Sudachi or MeCab via fugashi),
  │     coverage computation, verification pipeline
  ├─ Speech: TTS, ASR, forced alignment, F0/pitch analysis
  └─ Postgres/SQLite: learner model, logs, content store
```

An `LLMProvider` interface hides whether a call goes through the Agent SDK (subscription) or the Messages API (key), so a policy change is a config flip. Offline, the next 2–3 days of episodes, audio, and Echo contexts are cached and FSRS runs locally on the phone; only Cast calls and Capture need the network.

### 5.2 Model selection, caching, structured outputs, latency

Prices below are as reported by multiple pricing trackers in November 2026; verify on Anthropic's pricing page before building.

| Task | Model | Why |
|---|---|---|
| Real-time Cast conversation turns, live glosses | Haiku 5.5 ($0.10/$0.50 per M tokens in/out; cache reads $0.01) [condense](https://condense.chat/blog/claude-api-pricing-explained/) [tldl](https://www.tldl.io/resources/anthropic-api-pricing) | Latency and volume |
| Edge Stream generation, Echo context rendering, CF classification | Sonnet 5.5 ($2/$10; cache reads $0.10) [condense](https://condense.chat/blog/claude-api-pricing-explained/) | Quality of natural L2 text |
| Placement production scoring, weekly model audit, error-audit sampling | Opus 5.5 ($4/$20) [saygm](https://saygm.com/blog/claude-api-pricing) | Highest-stakes judgments |

- **Prompt caching:** the learner profile, character bibles, style guides, and target-item lists sit in a stable cached prefix; per-turn content goes after it.
- **Structured outputs:** every generation returns JSON — text, per-token annotations, target items used, a self-reported uncertainty flag — validated against a schema.
- **Batch API:** for non-urgent generation on the API path, at half price. [reflektlab](https://reflektlab.ai/blog/claude-api-pricing/)
- **Latency budget for voice calls (target under ~1.2 s to first audio):** streaming ASR, end-of-speech detection, Haiku streaming, TTS of the first clause as soon as it completes, and pre-generated filler acknowledgments. CF decisions run asynchronously on Sonnet and surface after the turn, so conversation flow isn't blocked.

**Estimated API cost per daily session (API-key path):**

| Component | Haiku-heavy | Sonnet-heavy |
|---|---|---|
| 10-min Cast call (~20 turns, ~5k cached context/turn, ~150 output tokens/turn) | <$0.01 | ~$0.05–0.25 |
| Edge Stream + Echo generation (~30k input, ~10k output, incl. verification) | ~$0.01 | ~$0.15 |
| Opus scoring/audit (amortized) | ~$0.05 | ~$0.10 |
| **Total per day** | **~$0.05–0.10** | **~$0.30–0.50** |

That is roughly $2–15/month, which fits easily within Max/Ultra API credits. Using the subscription path for batch generation makes the marginal LLM cost near zero, constrained instead by your plan's usage limits.

### 5.3 Speech stack

**TTS:**
- For Ear Gym and pitch-critical content, you need accent-controllable Japanese TTS. Options:
  - OpenJTalk-based engines (e.g., VOICEVOX, AivisSpeech), which allow per-accent-phrase accent editing (from background knowledge; verify).
  - Research systems such as UtterTune (2025), a LoRA on CosyVoice 2 that provides phoneme-level pitch-accent control in Japanese. [arxiv](https://arxiv.org/pdf/2508.09767)
  - A 2026 self-distilled TTS paper whose input notation marks the accent nucleus with an apostrophe and accent-phrase boundaries with a slash. [arxiv](https://arxiv.org/html/2609.17234v3)
- Drive accent targets from a pitch-accent dictionary rather than trusting the TTS defaults.
- For stories and Cast voices, use a high-quality multilingual neural TTS. Automatically check pitch on a sample by extracting F0 and comparing against dictionary patterns.

**ASR:**
- A Whisper-family model, run locally on the server or via a cloud provider, for transcription.
- Because general ASR "corrects" learner errors, pronunciation scoring uses forced alignment plus phone-level goodness-of-pronunciation scores.
- Pitch accent is scored by F0 extraction against the expected accent pattern. The open-source *akusento* scorer (F0 plus OpenJTalk labels) is a starting point; existing consumer pitch-accent apps (e.g., Aomi Japanese) have mixed user reviews. [google](https://play.google.com/store/apps/details?id=com.aomiapp.aomi) [github](https://github.com/raihan-js/akusento)

### 5.4 Learner knowledge model and data schema

Core tables: **item** (lexeme, sense, kanji, construction, phoneme contrast, or accent pattern, with frequency rank, difficulty b, domain and JLPT tags); **learner_item** (separate receptive and productive p_known, FSRS stability/difficulty/due date, counts of exposures, gloss taps, correct and erroneous productions); **exposure** and **review_log** (every encounter and review with modality, context, rating, latency); **utterance** (audio, ASR text, error tags, CF type, whether self-repaired, speech rate, pitch score); **content** (text, audio, target items, coverage for this learner, verification status and scores); **character** (bible, register, memory summary, storyline state); and **goal** (kind, target, deadline, target media). Exposures nudge p_known via a simple Bayesian update (a gloss tap is weak evidence of not knowing; a passed comprehension check is weak evidence of knowing), reviews update FSRS, and a weekly job re-fits item difficulties from your own data while an Opus audit samples 20 items for sanity checks.

### 5.5 Content verification — preventing the app from teaching errors

LLMs produce fluent but sometimes unnatural or subtly wrong L2 text, especially collocations, particles, and register. The pipeline:

1. **Constrained generation:** a prompt with explicit target items, coverage budget, register, and topic.
2. **Deterministic checks:** morphological analysis; coverage is computed against the learner model, not the LLM's self-report; regenerate if outside 95–98% or if target items are missing.
3. **Independent critique:** a second pass (different model tier or adversarial prompt) flags grammar, naturalness, and register problems with severity scores; high severity means regenerate.
4. **Corpus grounding:** a target item's first introduction uses a sentence drawn from a vetted corpus when possible; generated contexts are used for later Echo reviews.
5. **Feedback hygiene:** CF is only given on errors confirmed by both the conversation model and the async Sonnet classifier; uncertain cases are logged, not corrected, and a one-tap "this sounds wrong" button queues items for periodic native review.

---

## Part 6 — MVP and Roadmap

### MVP (4–5 weeks, solo, with Claude Code)

| Week | Deliverable |
|---|---|
| 1 | Japanese lexicon with frequency ranks; Sudachi/fugashi pipeline; Anki .apkg importer to FSRS states; vocabulary-size CAT (yes/no + pseudo-words, Rasch); initial knowledge model |
| 2 | Edge Stream: Agent SDK batch generator with coverage enforcement and a verification pass; TTS audio; Android reader/player with tap-to-gloss and exposure logging |
| 3 | Echo: local FSRS scheduler; reviews rendered as fresh generated contexts; receptive + productive modes |
| 4 | One Cast character: text chat first, then push-to-talk voice (Haiku via API key); prompts-first CF on 3–5 target constructions |
| 5 | Honest dashboard: vocabulary size with interval, coverage of one chosen target text, retention rate; self-experiment logging |

**Built-in N-of-1 experiment (for your rationalist side):** randomize new items into conditions (e.g., fresh-context Echo vs fixed-card review; prompts vs recasts) and measure 30-day retention. Within a few months you'll have personal effect sizes rather than relying on mine.

### Roadmap

- **v0.2 (months 2–3):** Ear Gym with pitch-accent HVPT and a speed ladder; Forge 4/3/2 with speech metrics; listening threshold display.
- **v0.3:** multi-character Cast with persistent storylines and voice; Capture (OCR + coverage analysis).
- **v0.4:** beginner mode with Metamorphosis A/B; a second language (e.g., Spanish) to test language-generality.
- **v1.0:** monthly re-placement validation; projected-hours model calibrated on your own data; export to human tutors.

---

## Part 7 — Risks and Open Questions

1. **LLM L2 errors.** Even strong models produce unnatural collocations and particle choices; verification reduces but does not eliminate this, and keigo/register are the main risk areas in Japanese.
2. **Over-reliance on generated input.** Generated text tends toward the "average"; shift the mix toward selected authentic content as coverage rises.
3. **Measurement drift / Goodhart.** Use independent re-placement and occasional external tests (JLPT practice exams).
4. **Evidence gaps.** No RCT tests this combination; chatbot meta-analyses are short-term with weak controls; synthetic-voice HVPT is unvalidated; diglot weave is weakly supported.
5. **Parasocial dynamics.** Persistent characters can substitute for human interaction; nudge toward human practice once speaking metrics cross thresholds.
6. **Policy volatility.** Anthropic's subscription and Agent SDK rules changed repeatedly in 2026; keep the provider abstraction.
7. **Speech technology limits.** ASR bias against accented speech; pitch-accent scoring of connected speech (accent sandhi) is harder than for single words. [arxiv](https://arxiv.org/pdf/2212.08321)
8. **Time cost of building.** The biggest risk to your learning is building instead of studying. Use the MVP from week 2 onward and timebox development.