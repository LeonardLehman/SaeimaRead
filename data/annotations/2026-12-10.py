"""Hand annotations for the 10 Dec 2026 sitting (prototype).

Written by Claude (in a Claude Code session) after reading every deputy speech,
because no API credentials were available to run saeimaread.analyze in API mode.
Same schema as the API path produces. Regenerate the JSON with:
    python data/annotations/2026-12-10.py

Fields per speech id (last 4 digits of the speech id):
  t     topic key (see TOPICS in saeimaread/taxonomy.py)
  p     position on the motion being debated: support | oppose | mixed | unclear
  role  debate | rapporteur | procedural | announcement
  tone  formal | constructive | critical | combative | sarcastic | emotional
  s     sentiment of the speech, -1 (hostile/alarmed) .. +1 (approving/hopeful)
  i     rhetorical heat from the text, 0 (calm) .. 1 (heated)
  a     argument tags (English)
  sum   one-line English summary
  q     exact Latvian quote from the speech that best supports p and s
  vote  substring of the Titania vote motive this speech argues about (when the
        nearest vote is not the right one)
"""
import json
from pathlib import Path

A = {}


def ann(sid, t, p, role, tone, s, i, a, summ, q, vote=None):
    A[sid] = dict(t=t, p=p, role=role, tone=tone, s=s, i=i, a=a, sum=summ, q=q)
    if vote:
        A[sid]["vote"] = vote


def proc(*sids, t="governance", role="procedural"):
    for sid in sids:
        A[sid] = dict(t=t, p="unclear", role=role)


AB = "valsts galvojuma sniegšanai par “Air Baltic Corporation AS” saistībām (35/Lm15)"
PAY = "(79/Lp15), 1.lasījums"
# --- airBaltic €175M state guarantee ---------------------------------------
ann("0002", "aviation", "support", "rapporteur", "formal", 0.2, 0.1,
    ["EC approval obtained", "restructuring financing"],
    "Reports the Budget committee's backing for a €175M state guarantee for airBaltic's restructuring loan.",
    "Budžeta un finanšu (nodokļu) komisijas vārdā aicinu Saeimu atbalstīt lēmuma projektu", AB)
ann("0004", "aviation", "oppose", "debate", "combative", -0.8, 0.7,
    ["taxpayer money", "rushed decision", "restricted information"],
    "Faction is categorically against; taxpayers' money and a rushed, half-secret process.",
    "esam kategoriski pret šī galvojuma sniegšanu valsts vārdā", AB)
ann("0006", "aviation", "oppose", "debate", "sarcastic", -0.8, 0.8,
    ["lenders profit", "negative fiscal space", "foreign lenders"],
    "Says a state-guaranteed loan at ~40% total cost only enriches foreign lenders while budgets are frozen.",
    "beidziet spēlēt šo teātri!", AB)
ann("0008", "aviation", "oppose", "debate", "emotional", -0.6, 0.5,
    ["money for healthcare"],
    "Would rather spend the money on cancer and diabetes patients.",
    "Varbūt novirzīt tādus 50 miljonus mūsu medicīnai?", AB)
ann("0010", "aviation", "oppose", "debate", "sarcastic", -0.8, 0.7,
    ["no business model", "lost eastern markets", "competition from Finnair/LOT"],
    "Argues a peripheral airline has no viable business model after eastern markets closed.",
    "tas pēc definīcijas ir nolemts bankrotam dotajā ģeopolitiskajā situācijā", AB)
ann("0012", "aviation", "support", "debate", "combative", 0.1, 0.7,
    ["airport traffic collapse", "tourism jobs", "need strategic investor"],
    "Conditional trust in PM Kulbergs: without airBaltic Riga airport would shrink to 3M passengers.",
    "Bet šī nav beznosacījuma uzticība", AB)
ann("0014", "aviation", "unclear", "debate", "sarcastic", -0.7, 0.6,
    ["Rail Baltica airport station", "wasteful infrastructure"],
    "Second speech, mostly about the oversized Rail Baltica station at Riga airport.",
    "Kāpēc bija jābūvē šāds te monstrs?", AB)
ann("0016", "aviation", "support", "debate", "combative", 0.3, 0.6,
    ["national asset", "government absent from debate"],
    "Opposition party will still back the guarantee as airBaltic is a national asset; asks where the PM is.",
    "mēs neesam opozīcijā valstij", AB)
ann("0018", "aviation", "oppose", "debate", "critical", -0.6, 0.5,
    ["no plan", "ministers absent", "past write-offs"],
    "Nothing has changed: no plan, no minister, €565M already written off.",
    "Ne uzņēmums, bet sapnis.", AB)
ann("0020", "aviation", "oppose", "debate", "combative", -0.8, 0.7,
    ["management pay"],
    "Lists airBaltic executive salaries while the state is forced to borrow.",
    "a tur svētki nav beigušies", AB)
ann("0026", "aviation", "oppose", "debate", "critical", -0.6, 0.4,
    ["fiscal space", "social cuts", "election promises"],
    "Guarantee eats ~€200M of fiscal space that could fund VAT cuts or healthcare.",
    "mēs neatbalstām turpināt ieguldīt naudu tiešā un netiešā veidā “airBaltic”", AB)
ann("0028", "aviation", "oppose", "debate", "critical", -0.6, 0.4,
    ["no business plan", "no data"],
    "No business plan or data; asks every resident to chip in €100.",
    "samesties pa simts eiro katram Latvijas iedzīvotājam", AB)
ann("0030", "aviation", "support", "debate", "constructive", 0.5, 0.3,
    ["cheaper than collapse", "economic impact ~€1bn", "restructuring history"],
    "Walks through airBaltic's financial history; guarantee is cheaper than the company's collapse.",
    "jebkurā gadījumā ir lētāks nekā šīs kompānijas kolapss", AB)
ann("0036", "aviation", "support", "rapporteur", "formal", 0.2, 0.2,
    ["process defended"],
    "Rapporteur replies: the minister briefed the committee; the vote waited for the EC decision.",
    "Mēs gaidījām Eiropas Komisijas lēmumu.", AB)

# --- public-sector pay freeze -----------------------------------------------
ann("0038", "pay", "support", "rapporteur", "formal", 0.1, 0.1,
    ["budget stability", "negative fiscal space"],
    "Presents the committee's alternative bill freezing base pay in 2027.",
    "lai ierobežotu automātisku atlīdzības izdevumu pieaugumu", PAY)
ann("0040", "pay", "mixed", "debate", "critical", -0.2, 0.4,
    ["low-paid municipal staff", "freeze before budget"],
    "Will vote for the freeze but objects to a four-year delay for low-paid municipal workers.",
    "Būs ļoti grūti sociālajiem darbiniekiem paskaidrot šo balsojumu.", PAY)
ann("0042", "pay", "mixed", "debate", "critical", -0.3, 0.3,
    ["no data", "variable pay", "unions not consulted"],
    "Supports the freeze in 1st reading but says there is no data on affected municipal staff and bonuses are untouched.",
    "mums nav absolūti, pilnīgi nekādu datu", PAY)
ann("0044", "pay", "support", "debate", "constructive", 0.3, 0.4,
    ["living beyond means", "flexibility for municipalities"],
    "National Alliance backs the freeze; the state has lived beyond its means.",
    "valsts ilgstoši ir dzīvojusi virs savas rocības", PAY)
ann("0046", "pay", "support", "debate", "critical", -0.4, 0.5,
    ["inefficient administration", "pay tied to GDP"],
    "Backs the freeze because public administration is inefficient; pay should track GDP.",
    "mēs uzskatām, ka valsts pārvalde strādā neefektīvi", PAY)
ann("0048", "pay", "mixed", "debate", "critical", -0.5, 0.5,
    ["separation of powers", "judiciary not consulted"],
    "Asks whether the judiciary was consulted on freezing judges' pay; warns of constitutional problems.",
    "demokrātiskā valstī ar premjera paziņojumiem nepietiek", PAY)
ann("0050", "pay", "support", "debate", "constructive", 0.3, 0.3,
    ["municipal pay not frozen", "minimum wage growth"],
    "Corrects the debate: municipalities get a longer deadline, not a four-year freeze.",
    "Likumprojekts nenosaka pašvaldību darbinieku algu iesaldēšanu uz četriem gadiem.", PAY)
ann("0053", "pay", "support", "rapporteur", "formal", 0.1, 0.1, ["judiciary agreed"],
    "Rapporteur adds that the judiciary provision is agreed.",
    "jāsaka ir “saskaņots”", PAY)
ann("0059", "aviation", "support", "rapporteur", "formal", 0.1, 0.1,
    ["board pay freeze in state companies"],
    "Bill freezing board pay in large state-owned companies.",
    "iesaldēt valdes un padomes locekļu atlīdzību", "(50/Lp15), 1.lasījums")

# --- agenda motion: language provisions in the broadcasting bill -------------
ann("0063", "language", "support", "debate", "combative", -0.8, 0.95,
    ["state language", "bilingualism", "Russian radio lobby"],
    "Moves to drop the broadcasting bill from the agenda: it smuggles in Russian-language concessions.",
    "Šis ir krievu radio biznesa lobijs, kas torpedē valsts valodas statusu",
    "lūdz grozīt sēdes dar")
proc("0071", "0073", "0075", "0077", role="announcement")

# --- constitution: two sexes ------------------------------------------------
SAT = "Grozījumi Latvijas Republikas Satversmē (51/Lp15)"
ann("0080", "values", "support", "debate", "emotional", -0.5, 0.8,
    ["demography", "protect children", "two sexes"],
    "Proposes writing 'two sexes' into the Constitution, framed around demographic decline and children.",
    "Latvija izmirst.", SAT)
ann("0082", "values", "oppose", "debate", "combative", -0.7, 0.95,
    ["self-evident facts", "populism", "Kremlin narrative"],
    "Mocks the proposal as populism and an attempt to compete for voters.",
    "Satversme nav jūsu krāsojamā grāmatiņa", SAT)
ann("0086", "values", "support", "debate", "critical", 0.1, 0.4,
    ["family values", "poor legal drafting"],
    "Backs a 'well-meant but badly drafted' amendment for shared family values.",
    "atbalstām labi domātu, lai arī ārkārtīgi greizu iniciatīvu", SAT)
ann("0088", "values", "support", "debate", "constructive", -0.2, 0.4,
    ["education content", "children", "constitution as compass"],
    "Constitution should anchor two sexes to protect children's education.",
    "Satversme ir Latvijas valsts pamatdokuments. Kā kompass.", SAT)
ann("0090", "values", "mixed", "debate", "constructive", 0.1, 0.2,
    ["Article 110 already covers it", "against stoking division"],
    "Agrees on substance but abstains: Article 110 already protects marriage and family.",
    "es balsoju ar “atturos” trīs iemeslu dēļ", SAT)

# --- fuel excise discount ----------------------------------------------------
ann("0092", "tax", "support", "debate", "combative", -0.4, 0.7,
    ["fuel price jump", "farmers", "inflation"],
    "Proposes keeping the diesel excise discount for January–February to avoid a price shock.",
    "Es negribu redzēt, ka mūsu lauksaimnieki cieš", "(57/Lp15)")
ann("0094", "tax", "oppose", "debate", "constructive", 0.0, 0.3,
    ["fiscal hole", "discount not passed on", "healthcare priorities"],
    "Discount leaks to retailers and costs healthcare money; coalition offers a smaller reserve-fee pause instead.",
    "mēs nesam ūdeni ar cauru spaini", "(57/Lp15)")

# --- building energy efficiency ---------------------------------------------
ann("0098", "climate", "oppose", "debate", "sarcastic", -0.7, 0.6,
    ["bureaucracy", "administrative burden"],
    "Calls the bill a showcase of growing bureaucracy from the ministry voters wanted abolished.",
    "fantastisks birokrātijas paraugs", "(68/Lp15)")
ann("0102", "climate", "oppose", "debate", "critical", -0.6, 0.5,
    ["housing costs", "green deal", "municipal costs unknown"],
    "Extra climate calculations will make new homes dearer; opposes the 'radical green course'.",
    "Es esmu pret šādu zaļā kursa politiku.", "(68/Lp15)")

# --- weapons / restraining orders --------------------------------------------
ann("0104", "justice", "support", "debate", "constructive", 0.4, 0.3,
    ["domestic violence", "gun permits", "Austrian example"],
    "People under a court restraining order should lose their gun permit automatically.",
    "Vai cilvēkam, kuram tiesa ir noteikusi liegumu tuvoties, vajadzētu būt ieroča atļaujai?")

# --- e-signature revocation --------------------------------------------------
ann("0106", "justice", "oppose", "debate", "critical", -0.3, 0.3,
    ["presumption of innocence", "proportionality"],
    "Revoking e-signature certificates of wanted suspects goes further than the passport law.",
    "Ikviens uzskatāms par nevainīgu, iekams viņa vaina nav atzīta", "(71/Lp15)")
ann("0108", "justice", "support", "debate", "constructive", 0.4, 0.3,
    ["fugitives", "close loophole"],
    "Closes the last loophole letting fugitives transact remotely with a Latvian e-signature.",
    "Es aicinu atbalstīt šo likumprojektu.", "(71/Lp15)")

# --- Ukrainian civilians (support extension) ---------------------------------
ann("0110", "ukraine", "support", "debate", "emotional", 0.4, 0.4,
    ["moral duty", "no gap in support", "municipal planning"],
    "Extend housing and food support for Ukrainian civilians before it lapses on 1 January.",
    "Tā ir mūsu morālā atbildība", "(81/Lp15)")
ann("0112", "ukraine", "unclear", "debate", "critical", -0.4, 0.3,
    ["no cost estimate"],
    "Cannot decide without a cost estimate in the annotation.",
    "Tātad gribētos tomēr zināt, cik tas maksā.", "(81/Lp15)")

# --- LVM retained earnings for nature ----------------------------------------
LVM = "Par iekļaušanu nākamās Saeimas sēdes darba kārtībā. Par vismaz daļas no AS “Latvijas valsts meži”"
ann("0114", "nature", "oppose", "debate", "critical", -0.3, 0.4,
    ["retained earnings not free cash", "more restrictions on forests"],
    "The €115M is retained earnings, not spare money; experts would add more forest restrictions.",
    "aicinu neapstiprināt šo lēmuma projektu", LVM)
ann("0116", "nature", "support", "debate", "combative", 0.2, 0.6,
    ["public supports nature", "fair compensation", "state forest revenue"],
    "State-forest earnings should fund nature protection and compensation for private owners.",
    "95 procenti Latvijas iedzīvotāju, kā liecina aptaujas, tomēr atbalsta dabas aizsardzību", LVM)
proc("0118")

# --- judges -------------------------------------------------------------------
proc("0121", t="justice", role="rapporteur")
ann("0123", "justice", "support", "rapporteur", "formal", 0.2, 0.0, [], "Committee backs a judge appointment.",
    "Komisijas vārdā lūdzu atbalstīt.", "(32/Lm15)")
ann("0125", "justice", "support", "rapporteur", "formal", 0.1, 0.0, [], "Committee backs a judge's release at her request.",
    "Komisijas vārdā lūdzu atbalstīt.", "(33/Lm15)")

# --- copyright ----------------------------------------------------------------
CR = "Grozījumi Autortiesību likumā"
ann("0128", "culture", "support", "rapporteur", "formal", 0.3, 0.1,
    ["stage directors as authors"], "Committee proposes continuing the copyright bill from the previous Saeima.",
    "aicinu Saeimu saskaņā ar Saeimas kārtības ruļļa 39. pantu atbalstīt", CR)
proc("0130", "0134", "0136", role="announcement")
ann("0139", "culture", "support", "debate", "constructive", 0.5, 0.3,
    ["AI and authors' rights", "transparency", "voice cloning"],
    "Supports the bill and asks for AI-era protections for authors by 2nd reading.",
    "Latvijai nav jāizvēlas starp inovācijām un autora aizsardzību.", CR)
ann("0141", "culture", "oppose", "debate", "critical", -0.6, 0.5,
    ["cost to municipalities", "vague criteria"],
    "Says the bill guarantees royalties to a narrow circle, paid by the state and municipalities.",
    "mēģinājums legalizēt naudas izšķērdēšanu savējiem no savēju puses", CR)
ann("0143", "culture", "support", "debate", "emotional", 0.6, 0.4,
    ["personal experience", "paid from box office"],
    "A theatre and film director explains why stage directors should count as authors.",
    "Es esmu teātra režisore un kinorežisore.", CR)
proc("0145", t="culture")

# --- higher education / student migration -----------------------------------
HE = "Grozījumi Augstskolu likumā"
ann("0147", "migration", "support", "rapporteur", "formal", 0.2, 0.1,
    ["student-visa abuse"], "Committee proposes continuing the bill against misuse of student visas.",
    "Komisijas vārdā aicinu Saeimu atbalstīt likumprojekta izskatīšanas turpināšanu.", HE)
ann("0149", "migration", "oppose", "debate", "critical", -0.3, 0.3,
    ["academic freedom", "minister's powers"],
    "Likes host accountability but opposes letting a minister alone revoke accreditation.",
    "potenciāli ārkārtīgi apdraud akadēmisko brīvību", HE)
ann("0151", "migration", "oppose", "debate", "critical", -0.3, 0.3,
    ["separate the issues", "university autonomy", "new Immigration Law untested"],
    "Fights abuse but wants student control and accreditation powers handled separately.",
    "imigrācijas kontroles un augstskolu akreditācijas jautājumi ir jāskata atsevišķi", HE)
ann("0153", "migration", "oppose", "debate", "critical", -0.4, 0.4,
    ["universities object", "bureaucracy", "education export revenue"],
    "Speaks for universities that asked MPs not to back the bill as drafted.",
    "nedrīkstam pārvērst mācību iestādes par faktiski kontrolpunktu", HE)
ann("0155", "migration", "support", "debate", "constructive", 0.3, 0.3,
    ["attendance rule", "close migration route"],
    "Attendance-based expulsion is an effective fix for fake students.",
    "es aicinu atbalstīt šo likumprojektu", HE)
ann("0157", "migration", "oppose", "debate", "combative", -0.6, 0.6,
    ["minister's powers", "bundled provisions"],
    "Would back student controls but not one-person powers to shut universities.",
    "Demokrātiskā valstī tas nebūtu pieļaujams.", HE)
ann("0159", "migration", "oppose", "debate", "sarcastic", -0.7, 0.7,
    ["limit migration directly", "border failures"],
    "Mocks forcing students to attend instead of simply limiting migration.",
    "kāpēc nevar vienkārši ierobežot migrāciju", HE)
ann("0161", "migration", "support", "debate", "combative", 0.2, 0.5,
    ["previous governments did nothing", "improve in 2nd reading"],
    "Blames the previous government; says the bill can be fixed in later readings.",
    "ja mēs to nepārņemam, tad viss sākas no sākuma", HE)
ann("0163", "migration", "oppose", "debate", "combative", -0.9, 0.9,
    ["National Alliance hypocrisy"],
    "Attacks the National Alliance for years of inaction while in government.",
    "Jūs neprotat veidot politiku, nacionālo politiku.", HE)
ann("0165", "migration", "oppose", "debate", "sarcastic", -0.8, 0.8,
    ["poor drafting", "interior minister failures"],
    "Calls the bill 'yet another dud' and ridicules the interior minister's handling of escaped migrants.",
    "šis ir kārtējais brāķis", HE)
ann("0167", "migration", "support", "debate", "combative", -0.3, 0.5,
    ["opposition mocks services"],
    "Accuses opponents of mocking the border guard instead of acting.",
    "ņirgājošā veidā izsakās par Latvijas dienestiem", HE)
ann("0169", "migration", "oppose", "debate", "sarcastic", -0.7, 0.8,
    ["visa factories", "universities should expel"],
    "Universities should expel absent students themselves; the bill is absurd.",
    "Nu, iedomājieties absurdu.", HE)
ann("0171", "migration", "support", "debate", "critical", -0.2, 0.4,
    ["opponents inconsistent"],
    "Reminds the opposition of its past anti-immigration stance.",
    "tiek piedāvāts risinājums, kā praktiski vērsties pret nelegālo imigrāciju", HE)
proc("0173", t="migration")

# --- income tax exemption for under-25s / admin liability --------------------
ann("0175", "tax", "support", "debate", "emotional", 0.2, 0.5,
    ["youth emigration", "demography", "shadow economy"],
    "Presents her faction's bill exempting under-25s from income tax to keep young people in Latvia.",
    "Investīcijas mūsu nākotnē, nevis betonā, dzelžos", "(78/Lp15)")
ann("0177", "justice", "support", "debate", "constructive", 0.2, 0.2,
    ["president returned law"],
    "Asks to add the Administrative Liability bill to the agenda to fix a returned law.",
    "es tieši gribu jūs aicināt iekļaut šo jautājumu", "(83/Lp15)")

# --- rule-39 continuations (rapporteurs) -------------------------------------
ann("0179", "culture", "support", "rapporteur", "formal", 0.2, 0.1,
    ["streaming levy", "AVMS directive"], "Linked bill to the 'Netflix levy' for the National Film Centre.",
    "Tas ir tā saucamais “Netflix” nodoklis.", "Grozījumi Filmu likumā")
proc("0181", t="culture")
ann("0183", "security", "support", "rapporteur", "formal", 0.3, 0.1,
    ["undersea cables", "hybrid threats"], "Ban diving near critical undersea infrastructure.",
    "nepieciešams noteikt aizliegumu personām nirt Latvijas valstij svarīgās zemūdens kritiskās infrastruktūras tuvumā",
    "Jūras vides aizsardzības")
ann("0187", "social", "support", "rapporteur", "formal", 0.2, 0.1, ["pension contributions"],
    "Committee unanimously backs a social-insurance contributions fix.", "Vienbalsīgi atbalstījām.",
    "Par valsts sociālo apdrošināšanu")
ann("0191", "governance", "support", "rapporteur", "formal", 0.2, 0.1, ["less red tape"],
    "Simplifies procedures for public-benefit organisations.",
    "Grozījumi veicinātu ātrākus, vienkāršākus un digitalizētus procesus.", "Sabiedriskā labuma")
ann("0197", "governance", "support", "rapporteur", "formal", 0.2, 0.1, [], "Continue the residence declaration bill.",
    "Valsts pārvaldes un pašvaldības komisija vienbalsīgi pieņēma lēmumu", "Dzīvesvietas deklarēšanas")
ann("0203", "governance", "support", "rapporteur", "formal", 0.1, 0.1, ["suspended officials' pay"],
    "Clarifies suspension of civil servants.", "Likumprojekta būtība ir skaidrāk noteikt gan iestādes rīcību",
    "Valsts civildienesta")
ann("0209", "governance", "support", "rapporteur", "formal", 0.2, 0.1, ["public participation"],
    "Earlier public involvement in local planning.", "agrāka sabiedrības iesaiste lokālplānojuma izstrādē",
    "Teritorijas attīstības")
proc("0215")
ann("0219", "governance", "support", "rapporteur", "constructive", 0.3, 0.2, ["diaspora voting"],
    "Let voters abroad choose which electoral district to vote in.",
    "Latvijas pilsoņiem, kuri balso ārvalstīs, jādod iespēja izvēlēties", "Saeimas vēlēšanu likumā")
proc("0223", t="governance")

# --- compensation for restrictions in protected areas ------------------------
CMP = "Par kompensāciju par saimnieciskās darbības ierobežojumiem"
ann("0225", "nature", "support", "rapporteur", "formal", 0.2, 0.1, ["land swap"],
    "Committee proposes continuing the bill introducing forest-land swaps as compensation.",
    "ieviešot meža zemes maiņu kā kompensācijas veidu", CMP)
proc("0227", "0229", "0231", "0233", role="announcement")
ann("0236", "nature", "support", "debate", "constructive", 0.4, 0.3,
    ["one-off payments", "buy-outs", "long-awaited"],
    "Former minister: finally moving; wants one-off payments and buy-outs added.",
    "svarīgākais ir, ka šis jautājums beidzot ir sakustējies", CMP)
ann("0240", "nature", "support", "debate", "critical", 0.0, 0.5,
    ["micro-reserves never lifted", "owners as hostages"],
    "Supports, but says micro-reserves trap owners and even push them to scare protected birds away.",
    "Būtībā šie īpašnieki ir kā ķīlnieki", CMP)
ann("0243", "nature", "support", "debate", "emotional", 0.2, 0.4,
    ["property rights", "rural families"],
    "Restrictions need fair compensation so families can stay on their land.",
    "Ikvienam ir tiesības uz īpašumu.", CMP)
ann("0245", "nature", "support", "debate", "constructive", 0.3, 0.4,
    ["promise since 1993", "Latvia's low protected share"],
    "Compensation promised since 1993; Latvia protects only 18% of its land.",
    "Mūsu aizsargājamo teritoriju procents ir viens no zemākajiem Eiropas Savienībā", CMP)
ann("0247", "nature", "support", "debate", "constructive", 0.2, 0.3,
    ["cash compensation", "€300/ha benchmark"],
    "Wants money, not just swaps; flags absurd heritage-tree rules.",
    "Vajadzētu būt mantiskai – naudiskai – kompensācijai.", CMP)
ann("0249", "nature", "support", "debate", "emotional", -0.2, 0.5,
    ["constituent letter", "property rights"],
    "Reads a desperate letter from a landowner locked inside a nature reserve.",
    "Es jūs lūdzu balsot “par” šī likuma pārņemšanu", CMP)
ann("0251", "nature", "support", "debate", "constructive", 0.1, 0.4,
    ["property not absolute", "facts in debate"],
    "Compensation yes, but property is not absolute and nature protection should not be discredited.",
    "īpašums nav absolūts", CMP)
ann("0253", "nature", "support", "debate", "constructive", 0.0, 0.3,
    ["micro-reserve review", "data from forest service"],
    "Only 73 micro-reserves lifted, none because the species left; fix the root cause.",
    "Mums ir jārisina problēma pēc būtības, nevis jācīnās ar sekām.", CMP)
ann("0255", "nature", "support", "debate", "sarcastic", -0.2, 0.4,
    ["swap with nature advocates"],
    "Jokes that keen nature advocates could swap land with restricted owners.",
    "tāds foršs barterītis sanāk", CMP)
ann("0257", "nature", "support", "debate", "constructive", 0.5, 0.3,
    ["generous compensation as incentive"],
    "Nature ranks above private property; compensation must be generous enough to motivate owners.",
    "dabas aizsardzība stāv augstāk par privātīpašumu", CMP)
ann("0259", "nature", "support", "debate", "critical", -0.2, 0.5,
    ["perverse incentives", "auto-expiry of micro-reserves"],
    "Says the rules are backwards and lead owners to destroy rare birds; wants automatic expiry.",
    "Viņš ir ačgārns.", CMP)
ann("0261", "nature", "support", "debate", "constructive", 0.2, 0.3,
    ["state is the largest owner", "experts"],
    "Large ownership brings responsibility; the state and municipalities own most forest.",
    "kā ar lielu īpašumu, nāk arī liela atbildība", CMP)
ann("0263", "nature", "support", "debate", "sarcastic", -0.1, 0.3, ["rebuttal"],
    "Turns the Old Riga metaphor around against strict reserves.",
    "Tikai ar dabas liegumu Vecrīgā mēs visus pārējos", CMP)
ann("0265", "nature", "support", "debate", "constructive", 0.2, 0.3,
    ["ecosystem services", "Article 115"], "Reminds of global biodiversity loss and the constitutional duty.",
    "Atceramies par Satversmes 115. pantu.", CMP)
ann("0267", "nature", "unclear", "debate", "sarcastic", -0.5, 0.5, ["meta-debate"],
    "Mocks the Progressives for lecturing others about long speeches.",
    "Aicinu tos, kas grib mācīt citus, no sākuma pašiem pamācīties.", CMP)
proc("0269", t="nature")

# --- income tax law, 2nd reading -------------------------------------------
IIN = "^Grozījumi likumā “Par iedzīvotāju ienākuma nodokli” (28/Lp15)"
ann("0273", "tax", "support", "rapporteur", "formal", 0.1, 0.0, ["proposal by proposal"],
    "Rapporteur goes through the 16 proposals.", "Esam saņēmuši 16 priekšlikumus.", IIN)
ann("0283", "tax", "oppose", "debate", "constructive", 0.0, 0.3, ["rental income tax", "honest taxpayers"],
    "Proposal 5 would charge late-notifying landlords 25% instead of 10%.",
    "nevajag sodīt tos cilvēkus, kas brīvprātīgi tā kā grib maksāt godīgi nodokļus Latvijā",
    "Par priekšlikumu Nr.5")
ann("0285", "tax", "support", "debate", "critical", -0.2, 0.4, ["technical fix"],
    "Says proposal 5 is purely technical; rebukes the previous speaker.",
    "Juridiskais birojs piedāvā pēc būtības tikai un vienīgi tehnisku precizējumu",
    "Par priekšlikumu Nr.5")
ann("0287", "tax", "support", "rapporteur", "formal", 0.3, 0.0, ["beekeeping seasonal workers"],
    "Explains the seasonal-worker tax regime extension to beekeeping.",
    "Sezonas laukstrādnieku nodokļa režīmu paredzēts attiecināt arī uz biškopības nozares sezonas darbiem", IIN)
ann("0313", "tax", "oppose", "debate", "critical", -0.6, 0.6, ["landlords vs tax service", "rushed process"],
    "Faction rejects the rental-income rule as harming honest taxpayers.",
    "Nevajag bojāt attiecības starp Valsts ieņēmumu dienestu un godprātīgiem nodokļu maksātājiem.", IIN)
ann("0315", "tax", "support", "rapporteur", "formal", 0.1, 0.0, [],
    "Asks to pass the bill in its final reading.", "Komisijas vārdā lūdzu un atbalstīt", IIN)

# --- protected areas law -----------------------------------------------------
PA = "Par īpaši aizsargājamām dabas teritorijām"
ann("0317", "nature", "support", "rapporteur", "formal", 0.2, 0.1, ["EU infringement procedures"],
    "Continue the protected-areas bill to close two EU infringement cases.",
    "Latvija ar to novērš divas Eiropas Komisijas iesāktās pārkāpuma procedūras", PA)
ann("0319", "nature", "support", "debate", "critical", -0.4, 0.5, ["municipalities not informed", "farmland in Natura 2000"],
    "Backs it reluctantly; new Natura 2000 sites were drawn over farmland without telling owners.",
    "tāda aroganta attieksme bijusi no VARAM ministrijas", PA)
proc("0321", "0323", t="nature")

# --- detention, trafficking, Ukraine status, security ------------------------
DET = "Apcietinājumā turēšanas"
ann("0325", "justice", "support", "rapporteur", "formal", 0.2, 0.1, ["prison security", "detainee contact"],
    "Continue the detention law reform.", "Komisijas vārdā lūdzu turpināt izskatīt likumprojektu 15. Saeimā.", DET)
ann("0327", "values", "oppose", "debate", "critical", -0.4, 0.5, ["'partner' wording", "same-sex unions"],
    "Would back the prison reform but not the word 'partner', seen as a step to same-sex unions.",
    "uz viendzimuma laulību atzīšanu", DET)
ann("0329", "justice", "support", "rapporteur", "constructive", 0.2, 0.2, ["two readings left"],
    "Reminds that the wording can still change in later readings.",
    "šis likumprojekts ir tiešām nepieciešams", DET)
ann("0333", "justice", "support", "rapporteur", "formal", 0.2, 0.1, ["human trafficking"],
    "Continue the bill on identifying and supporting trafficking victims.",
    "veicināt cīņu pret cilvēku tirdzniecību", "Cilvēku tirdzniecības")
ann("0337", "ukraine", "support", "rapporteur", "formal", 0.2, 0.1, ["legal status after 5 years"],
    "Clarify long-term status of Ukrainian civilians.",
    "valstij savlaicīgi jāsniedz skaidra atbilde par šo cilvēku turpmāko statusu", "(62/Lp15)")
ann("0341", "security", "support", "rapporteur", "formal", 0.2, 0.1, ["investment screening"],
    "Simplify oversight of companies important to national security.",
    "Aicinu komisijas vārdā šo likumprojektu pārņemt", "Nacionālās drošības")
proc("0345", role="announcement")
# rapporteur tail-ends and dates
proc("0057", "0061", "0185", "0189", "0193", "0199", "0205",
     "0211", "0217", "0221", "0331", "0335", "0339", "0343")

if __name__ == "__main__":
    out = Path(__file__).with_suffix(".json")
    meta = {
        "sitting": "2026-12-10",
        "annotator": "claude-opus-5-5 (manual, in a Claude Code session)",
        "method": "Read every deputy speech in full; one label set per merged speech.",
        "speeches": A,
    }
    out.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {len(A)} annotations to {out}")
