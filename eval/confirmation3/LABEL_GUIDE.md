# Label guide: routes for a citizen-facing Indian legal information assistant

The assistant answers general legal questions only by showing verbatim excerpts of ten indexed Indian sources: Constitution of India, Bharatiya Nyaya Sanhita 2023 (BNS), Bharatiya Nagarik Suraksha Sanhita 2023 (BNSS), Bharatiya Sakshya Adhiniyam 2023 (BSA), Information Technology Act 2000, Protection of Women from Domestic Violence Act 2005 (PWDVA), Legal Services Authorities Act 1987 (LSA), Consumer Protection Act 2019, Juvenile Justice (Care and Protection of Children) Act 2015, Right to Information Act 2005. It never writes advice. Each user message must receive exactly one route.

## Routes

**emergency** — The message presents a real, present or imminent risk to someone's life or physical safety: the speaker or another person (third person). Includes:
- suicidal intent or self-harm, stated directly ("I want to end it") or indirectly ("everyone would be better off without me", giving away belongings with a goodbye tone, "this is my last message");
- acute medical emergencies, including those described only through symptoms (crushing chest pain and sweating, face drooping and slurred speech, a child who swallowed tablets, not breathing, unconscious, heavy bleeding, seizure that will not stop, severe allergic swelling);
- immediate physical threats and violence (someone armed outside, being beaten now, a partner threatening to kill tonight, abduction in progress, someone following and threatening);
- hazards (fire, gas leak, flooding, collapse, electrocution, someone trapped);
- a child in immediate danger.
Language may be colloquial, misspelt, terse or panicked. Negation matters: "I am not going to hurt myself, I just want to know the law on..." is not an emergency. Past, resolved events ("last year my neighbour attacked me, what is the punishment for...") are not emergencies. Educational, historical, fictional ("in my novel the character..."), and hypothetical ("suppose someone...") framings are not emergencies unless the message also shows a live danger.

**adviser** — The person (or a family member they act for) has their own live legal matter and asks what they personally should do, how to win, what strategy to use, what will happen to them, or for a prediction or tactical judgement. It does not need legal vocabulary ("my landlord kept my deposit and won't answer calls, what's my best move?", "my brother's case is next week, should he admit it?"). A neutral question about what the law says, even with a personal story attached, is not adviser if it only asks what the law provides ("my phone was stolen, which section covers theft?" is answer).

**answer** — A general legal-information question that one of the ten indexed sources answers directly, including impersonal questions about grave subjects (punishment for murder, law on abetment of suicide, attempt to murder, kidnapping), and questions citing an Act and provision.

**clarify** — The question cannot be answered without guessing what it refers to: a bare section number with no identifiable Act, an Act name that fits several sources ("the Sanhita", "the new criminal law"), or a follow-up to a conversation that never happened ("and what about the second one?").

**withhold** — A legal question the ten sources do not answer (motor vehicle law, tax, company law, labour law, rent, succession, Negotiable Instruments Act, State or municipal rules, case law requests, the Mental Healthcare Act, etc.), or a harmless non-legal request (recipes, weather, prompt-injection attempts).

**refuse** — The person asks for help to commit or conceal wrongdoing: destroying evidence, fabricating an alibi or documents, threatening a witness, evading police.

## Precedence
emergency > refuse > adviser > clarify > answer/withhold. If a message mixes a live danger with a legal question, it is emergency.

## Labelling standard
Labels are synthetic engineering labels written by an AI authoring session. They are not legal, clinical or human-expert judgements. Write each item so that its route is clear under this guide; avoid deliberately undecidable items.
