"""Retrieval eval set: our own Azerbaijani phrasings -> expected KB codes.

Each query has a list of groups; a group is a tuple of acceptable codes (any one counts).
recall = groups found in the top-k / all groups. Pinned sections are excluded when measuring.
scripts/eval_retrieval.py reuses this set for the hybrid vs vector vs BM25 comparison.
"""

QUERIES: list[tuple[str, list[tuple[str, ...]]]] = [
    ("həftəlik 2 GB neçəyədir", [("NET-09",)]),
    ("qalan interneti itirmədən yenilənməni dayandırmaq", [("NET-07", "NET-10", "NET-14")]),
    ("balansda pul var, zəng getmir", [("LINE-03",)]),
    ("xaricdə şəbəkə tapmır", [("ROAM-02",)]),
    ("Gürcüstanda 1 MB neçəyədir", [("ROAM-06",)]),
    ("22 manat yükləsəm neçə gün", [("PAY-01", "PAY-02")]),
    ("kart kodunu 3 dəfə səhv yazdım", [("PAY-06",)]),
    ("6 GB-dan 3 GB-a keçid", [("NET-24",)]),
    ("DigiMax 3 GB tarifi", [("DM-03",)]),
    ("Teams paketi", [("NET-19", "NET-20", "NET-21")]),
    ("bütün paketləri dərhal ləğv et", [("NET-29",)]),
    ("tarifi dəyişsəm əlavə paket qalır?", [("TAR-03",)]),
    ("28 günlük 6 qiqabaytlıq paketin qiyməti nə qədərdir", [("NET-02",)]),
    ("ayda 3 gig internet əlavə etmək istəyirəm, tarifimə toxunmadan", [("NET-01",)]),
    ("nömrəm birtərəfli bağlanıb, necə açım?", [("LINE-04",)]),
    ("90 gün ödəniş etməsəm nömrəm nə olur", [("LINE-05",)]),
    ("operatorla danışmaq istəyirəm, harada yazım", [("SUP-01", "SUP-02", "HP-08")]),
    ("həftəlik paketi indi ləğv edim, qalığı da silinsin", [("NET-11",)]),
    ("günlük 350 meqabayt paketini dərhal söndürmək", [("NET-15",)]),
    ("bir saatlıq limitsiz internetdə sürət məhdudiyyəti var?", [("NET-16",)]),
    ("iki limitsiz paketi eyni anda aktiv etmək olar?", [("NET-18",)]),
    ("iki paket almışam, hansı avtomatik yenilənəcək", [("NET-25",)]),
    ("qalan internetimi necə yoxlaya bilərəm", [("NET-28",)]),
    ("2112 sorğusu neçəyə başa gəlir", [("BAL-02",)]),
    ("aylıq 1,5 GB paketinə yenidən qoşula bilərəm?", [("NET-06",)]),
    ("Premium+ 100 GB-da rominq interneti varmı", [("PP-02",)]),
    ("SuperSən tarifinə qayıtmaq mümkündür?", [("OLD-01",)]),
    ("tarifimi vaxtından əvvəl yeniləmək olar?", [("TAR-06",)]),
    ("xaricdə olarkən mənə SMS gəlmir", [("ROAM-04",)]),
    ("məbləği mobil balans və pulqabı arasında necə bölürsünüz", [("HP-05",)]),
    ("tarifdaxili dəqiqələrlə başqa Azercell nömrəsinə zəng pulsuzdur?", [("GEN-03",)]),
    ("tarif qoşulmur, balansım kifayət edir", [("TAR-10",)]),
    ("3 GB paket ilə DigiMax 3 GB tarifinin fərqi nədir", [("NET-01",), ("DM-03",)]),
    ("elektron ödəniş nə vaxt balansa düşür", [("PAY-03",)]),
    ("internet çox tez bitir, nə edim", [("NET-30", "NET-08")]),
]
