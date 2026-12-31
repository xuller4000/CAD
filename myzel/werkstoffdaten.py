# Urheber: Tristan Glas, © 2026
"""Mitgelieferte Werkstoffe. Festigkeiten, Dehnung und Härte stehen so in der genannten Quelle, es sind Mindestwerte, wenn nichts anderes dabeisteht.

Aufbau: SAETZE ist eine Liste von Blöcken aus einer Quelle. Jede Zeile darin ist ein Werkstoff:
    Name | Werkstoffnummer | Festigkeit | Härte | weitere Felder (schlüssel=wert; ...)
Festigkeit: Rp/Rm/A in MPa, MPa, %. Hängt sie von der Dicke ab, stehen mehrere Stufen da: "16:900/1100/10; 40:750/1000/11" gilt bis 16 und bis 40 mm.
E in MPa, rho in g/cm³. Fehlen E, Dichte oder Querkontraktion im Datenblatt, steht der übliche Wert der Werkstoffgruppe da (UEBLICH)."""

GIESSEN = ("sandguss", "feinguss", "fraesen3", "fraesen5")
KNETEN = ("schmieden", "fraesen3", "fraesen5")
SPANEN = ("fraesen3", "fraesen5")
UEBLICH = "Die Querkontraktionszahl ist der übliche Wert der Werkstoffgruppe."

SWISS = "https://swisssteel-group.com/content-media/documents/Data-Sheets/"
MARKS = "https://www.marks-gmbh.de/afs/downloads/"
BIKAR = "https://www.bikar.com/fileadmin/Unterlagen_BIKAR/Unterlagen_BIKAR_deu/"
KE_GJS = "https://www.ke-ag.de/wp-content/uploads/2018/10/Kopie-von-Werkstofftabelle-GJS_ver2018-Tabelle1.pdf"
KE_GJL = "https://www.ke-ag.de/wp-content/uploads/2017/11/Werkstofftabelle_GJL.pdf"
SCHMIEDEBERG = "https://schmie-guss.de/wp-content/uploads/sites/4/2024/03/2024-Dihag_Schmiedeberg-Werkstoffdatenblatt-2.pdf"
FESTIGKEIT_GUSS = "https://www.schweizer-fn.de/festigkeit/festigkeitswerte/guss/stahlguss_start.php"
HANSER = "https://beckassets.blob.core.windows.net/product/readingsample/11952782/9783446431690_excerpt_005.pdf"
EN10293 = "https://www.roymech.co.uk/Useful_Tables/Matter/Steel_Data/Steel-10293.html"
ZOLLERN = "https://www.zollern.com/fileadmin/data/ZGF_ZGM_Gussteile/files/de/ZOLLERN-Broschuere_ZGF_Stahl-Legierungen_D.pdf"
BDG = "https://www.guss.de/fileadmin/user_upload/richtlinien/sand-_und_kokillenguss_aus_aluminium.pdf"
RHEINFELDEN = "https://rheinfelden-alloys.eu/wp-content/uploads/2017/01/Handbook-Primary-Aluminium-Casting-Alloys_RHEINFELDEN-ALLOYS_2016_EN.pdf"
ZAPP = "https://www.zapp.com/fileadmin/_documents/Downloads/materials/high_performance_alloys/de/"
NIKON = "https://nikon-slm-solutions.com/wp-content/uploads/"
TK_KUNST = "https://ucpcdn.thyssenkrupp.com/_binary/UCPthyssenkruppBAMXPlastics/7021d181-2fc6-4402-9922-770112272e3f/0750_Technische_Kunststoffe_10.2023.pdf"
ULTIMAKER = "https://um-support-files.ultimaker.com/materials/2.85mm/tds/"

# (gemeinsame Angaben, Zeilen)
SAETZE = [
    # Gusseisen
    (dict(gruppe="gjs", art="Sphäroguss", E=169000, nu=0.275, rho=7.1, verfahren=GIESSEN, quelle=KE_GJS, dazu=[SCHMIEDEBERG],
          hinweis="EN 1563, getrennt gegossene Probestücke bis 30 mm Wand."), """
        EN-GJS-450-18    | 5.3108 | 350/450/18 | 160 bis 190
        EN-GJS-350-22-LT | 5.3100 | 220/350/22 | 
        EN-GJS-400-18-LT | 5.3103 | 240/400/18 | 130 bis 165
        EN-GJS-400-18    | 5.3105 | 250/400/18 | 160 bis 190
        EN-GJS-400-15    | 5.3106 | 250/400/15 | 135 bis 180
        EN-GJS-450-10    | 5.3107 | 310/450/10 | 160 bis 210
        EN-GJS-500-7     | 5.3200 | 320/500/7  | 170 bis 230
        EN-GJS-500-14    | 5.3109 | 400/500/14 | 170 bis 200
        EN-GJS-600-3     | 5.3201 | 370/600/3  | 190 bis 270 | E=174000; rho=7.2
        EN-GJS-600-10    | 5.3110 | 470/600/10 | 200 bis 230 | E=170000; rho=7.0
        EN-GJS-700-2     | 5.3300 | 420/700/2  | 225 bis 305 | E=176000; rho=7.2"""),
    (dict(gruppe="gjs", art="Sphäroguss", E=176000, nu=0.275, rho=7.2, verfahren=GIESSEN, quelle="https://www.chemie.de/lexikon/Gusseisen_mit_Kugelgraphit.html", dazu=[KE_GJS],
          hinweis="EN 1563, getrennt gegossene Probestücke. E-Modul und Dichte wie EN-GJS-700-2."), """
        EN-GJS-800-2     | 5.3301 | 480/800/2  | """),
    (dict(gruppe="gjs", art="Sphäroguss, ausferritisch (ADI)", nu=0.275, rho=7.1, verfahren=GIESSEN, quelle=SCHMIEDEBERG, dazu=["https://www.nottaris.ch/pdf/adi_nottaris.pdf"],
          hinweis="EN 1564, getrennt gegossene Probestücke. Nach dem Vergüten hart, darum vorher zerspanen. E-Modul und Dichte von Nottaris."), """
        EN-GJS-800-10 (ADI)  | 5.3400 | 500/800/10  | 250 bis 310 | E=170000
        EN-GJS-900-8 (ADI)   | 5.3402 | 600/900/8   | 280 bis 340 | E=169000
        EN-GJS-1050-6 (ADI)  | 5.3403 | 700/1050/6  | 320 bis 380 | E=168000
        EN-GJS-1200-3 (ADI)  | 5.3404 | 850/1200/3  | 340 bis 420 | E=167000; rho=7.0
        EN-GJS-1400-1 (ADI)  | 5.3405 | 1100/1400/1 | 380 bis 480 | E=165000; rho=7.0"""),
    (dict(gruppe="gjl", art="Grauguss", nu=0.26, verfahren=GIESSEN, quelle=KE_GJL,
          hinweis="EN 1561, getrennt gegossene Probestücke mit 30 mm Durchmesser. Statt der Streckgrenze steht die 0,1-%-Dehngrenze da, der E-Modul ist die untere Grenze. Dickere Wände sind weicher."), """
        EN-GJL-150 | 5.1200 | 98/150/0.3  | 120 bis 200 | E=78000; rho=7.10; sigma_w=40
        EN-GJL-200 | 5.1300 | 130/200/0.3 | 150 bis 230 | E=88000; rho=7.15; sigma_w=50
        EN-GJL-250 | 5.1301 | 165/250/0.3 | 180 bis 255 | E=103000; rho=7.20; sigma_w=60
        EN-GJL-300 | 5.1302 | 195/300/0.3 | 180 bis 255 | E=108000; rho=7.25; sigma_w=75
        EN-GJL-350 | 5.1303 | 228/350/0.3 | 200 bis 275 | E=123000; rho=7.30; sigma_w=85"""),
    (dict(gruppe="gjm", art="Temperguss, weiß", E=175000, nu=0.26, rho=7.2, verfahren=GIESSEN, quelle=HANSER, dazu=[SCHMIEDEBERG, FESTIGKEIT_GUSS],
          hinweis="EN 1562, Probestab 12 mm. " + UEBLICH), """
        EN-GJMW-360-12 | 5.4201 | 190/360/12 | bis 200 | quelle=https://schmie-guss.de/wp-content/uploads/sites/4/2024/03/2024-Dihag_Schmiedeberg-Werkstoffdatenblatt-2.pdf; dazu=https://www.schweizer-fn.de/festigkeit/festigkeitswerte/guss/stahlguss_start.php
        EN-GJMW-400-5  | 5.4202 | 220/400/5  | bis 220
        EN-GJMW-450-7  | 5.4203 | 260/450/7  | bis 250
        EN-GJMW-550-4  | 5.4204 | 340/550/4  | bis 250"""),
    (dict(gruppe="gjm", art="Temperguss, schwarz", E=175000, nu=0.26, rho=7.2, verfahren=GIESSEN, quelle=HANSER, dazu=[FESTIGKEIT_GUSS],
          hinweis="EN 1562. " + UEBLICH), """
        EN-GJMB-350-10 | 5.4101 | 200/350/10 | bis 150
        EN-GJMB-450-6  | 5.4205 | 270/450/6  | bis 200
        EN-GJMB-500-5  |        | 300/500/5  | bis 215
        EN-GJMB-550-4  | 5.4207 | 340/550/4  | bis 230
        EN-GJMB-600-3  |        | 390/600/3  | bis 245
        EN-GJMB-650-2  | 5.4300 | 430/650/2  | bis 260
        EN-GJMB-700-2  | 5.4301 | 530/700/2  | bis 290
        EN-GJMB-800-1  | 5.4302 | 600/800/1  | bis 320"""),
    # Stahlguss
    (dict(gruppe="stahlguss", art="Stahlguss", E=210000, nu=0.3, rho=7.8, verfahren=GIESSEN, quelle=EN10293, dazu=[FESTIGKEIT_GUSS],
          hinweis="EN 10293, Dicke ist die maßgebende Wanddicke. " + UEBLICH), """
        G20Mn5            | 1.6220 | 30:300/480/20               |
        G20Mn5 +QT        | 1.6220 | 100:300/500/22              |
        GE200 +N          | 1.0420 | 300:200/380/25              |
        GE240 +N          | 1.0446 | 300:240/450/22              |
        GE300 +N          | 1.0558 | 30:300/600/15; 100:300/520/18 |
        G17Mn5 +QT        | 1.1131 | 50:240/450/24               |
        G24Mn6 +QT1       | 1.1118 | 50:550/700/12               |
        G24Mn6 +QT2       | 1.1118 | 100:500/650/15              |
        G28Mn6 +N         | 1.1165 | 250:260/520/18              |
        G28Mn6 +QT1       | 1.1165 | 100:450/600/14              |
        G26CrMo4 +QT1     | 1.7221 | 100:450/600/16              |
        G26CrMo4 +QT2     | 1.7221 | 100:550/700/10              |
        G34CrMo4 +QT1     | 1.7230 | 100:540/700/12; 150:480/620/10 |
        G34CrMo4 +QT2     | 1.7230 | 100:650/830/10              |
        G42CrMo4 +QT1     | 1.7231 | 100:600/800/12; 150:550/700/10 |
        G42CrMo4 +QT2     | 1.7231 | 100:700/850/10              |
        G30CrMoV6-4 +QT1  | 1.7725 | 100:700/850/14; 150:550/750/12 |
        G30CrMoV6-4 +QT2  | 1.7725 | 100:750/900/12              |
        G35CrNiMo6-6 +N   | 1.6579 | 150:550/800/12; 250:500/750/12 |
        G35CrNiMo6-6 +QT1 | 1.6579 | 100:700/850/12; 150:650/800/12 |
        G35CrNiMo6-6 +QT2 | 1.6579 | 100:800/900/10              |
        G32NiCrMo8-5-4 +QT1 | 1.6570 | 100:700/850/16; 250:650/820/14 |
        G32NiCrMo8-5-4 +QT2 | 1.6570 | 100:950/1050/10           |
        G30NiCrMo14 +QT1  | 1.6771 | 100:700/900/9; 150:650/850/7 |
        G30NiCrMo14 +QT2  | 1.6771 | 100:1000/1100/7             |"""),
    (dict(gruppe="stahlguss", art="Stahlguss, weichmartensitisch", E=200000, nu=0.3, rho=7.7, verfahren=GIESSEN, quelle=EN10293, dazu=[SWISS + "Stainless-Steel/1.4313_de.pdf"],
          hinweis="EN 10293, bis 300 mm Wand. E-Modul und Dichte wie das Knetgegenstück 1.4313. " + UEBLICH), """
        GX4CrNi13-4 +QT     | 1.4317 | 300:550/760/15  |
        GX3CrNi13-4 +QT     | 1.6982 | 300:500/700/15  |
        GX4CrNi16-4 +QT1    | 1.4421 | 300:540/780/15  |
        GX4CrNi16-4 +QT2    | 1.4421 | 300:830/1000/10 |
        GX4CrNiMo16-5-1 +QT | 1.4405 | 300:540/760/15  |"""),
    (dict(gruppe="stahlguss", art="Nichtrostender Stahlguss", E=200000, nu=0.3, rho=7.9, verfahren=GIESSEN, quelle=ZOLLERN,
          hinweis="Lösungsgeglüht und abgeschreckt. E-Modul und Dichte wie die Schmiedegüte. In der Ermüdung zählt er als Stahlguss, das liegt auf der sicheren Seite. " + UEBLICH), """
        GX5CrNi19-10 (1.4308)       | 1.4308 | 175/440/30 | 130 bis 200
        GX5CrNiNb19-11 (1.4552)     | 1.4552 | 175/440/20 | 130 bis 200
        GX2CrNiMo19-11-2 (1.4409)   | 1.4409 | 195/440/30 | 130 bis 200 | rho=8.0
        GX5CrNiMo19-11-2 (1.4408)   | 1.4408 | 185/440/20 | 130 bis 200 | rho=8.0
        GX5CrNiMoNb19-11-2 (1.4581) | 1.4581 | 185/440/20 | 130 bis 200 | rho=8.0
        GX2CrNiMoN22-5-3 (1.4470)   | 1.4470 | 420/600/20 |             | rho=7.8
        GX2CrNiMoN26-7-4 (1.4469)   | 1.4469 | 480/650/22 |             | rho=7.8
        GX2CrNiMoCuN25-6-3-3 (1.4517) | 1.4517 | 480/650/22 |           | rho=7.8"""),
    (dict(gruppe="stahlguss", art="Vergütungsstahl, Feinguss", E=210000, nu=0.3, rho=7.8, verfahren=("feinguss", "fraesen3", "fraesen5"), quelle=ZOLLERN, dazu=[FESTIGKEIT_GUSS],
          hinweis="Vergütet, für Feinguss. " + UEBLICH), """
        25CrMo4 (Feinguss)   | 1.7218 | 600/750/10  |
        34CrMo4 (Feinguss)   | 1.7220 | 700/850/10  |
        42CrMo4 (Feinguss)   | 1.7225 | 800/900/10  |
        30CrNiMo8 (Feinguss) | 1.6580 | 800/1000/8  |
        50CrV4 (Feinguss)    | 1.8159 | 850/1100/6  |
        31CrMoV9 (Feinguss)  | 1.8519 | 900/1050/10 |"""),
    # Stahl
    (dict(gruppe="stahl", art="Baustahl", E=210000, nu=0.3, rho=7.85, verfahren=KNETEN, hinweis="EN 10025-2. Statt Rp0,2 steht die obere Streckgrenze da. " + UEBLICH,
          quelle="https://d2zo35mdb530wx.cloudfront.net/_binary/UCPthyssenkruppBAMaterialsSchulte/b77b3b4b-6b63-4ad2-9832-7e1d9890a9c4/Werkstoffdatenblatt-S355Jxx.pdf"), """
        S355J2 | 1.0577 | 16:355/470/22; 40:345/470/22; 63:335/470/21; 80:325/470/20; 100:315/470/20 |"""),
    (dict(gruppe="stahl", art="Baustahl", E=210000, nu=0.3, rho=7.85, verfahren=KNETEN, hinweis="EN 10025-2. Statt Rp0,2 steht die obere Streckgrenze da. " + UEBLICH,
          quelle="https://www.saarstahl.com/app/uploads/2016/03/S235JR_EN10025-2_2019-FL-D.pdf"), """
        S235JR | 1.0038 | 16:235/360/26; 40:225/360/26; 63:215/360/25; 100:215/360/24 |"""),
    (dict(gruppe="stahl", art="Baustahl", E=210000, nu=0.3, rho=7.85, verfahren=KNETEN, hinweis="EN 10025-2, Warmband bis 25 mm. " + UEBLICH,
          quelle="https://www.salzgitter-flachstahl.de/en/products/hot-rolled-products/steel-grades/non-alloy-structural-steels.html"), """
        S275JR | 1.0044 | 16:275/410/23; 25:265/410/23 |"""),
    (dict(gruppe="stahl", art="Feinkornbaustahl", E=210000, nu=0.3, rho=7.85, verfahren=SPANEN, hinweis="EN 10025-4, thermomechanisch gewalzt. Warm umformen kostet Festigkeit. " + UEBLICH,
          quelle="https://www.salzgitter-flachstahl.de/en/products/hot-rolled-products/steel-grades/fine-grain-structural-steels-thermomechanically-rolled.html"), """
        S420M | 1.8825 | 16:420/520/19; 25:400/520/19 |
        S460M | 1.8827 | 16:460/540/17; 25:440/540/17 |"""),
    (dict(gruppe="stahl", art="Feinkornbaustahl, vergütet", E=210000, nu=0.3, rho=7.85, verfahren=SPANEN, hinweis="EN 10025-6. Schweißen und Erwärmen nur nach Vorgabe des Herstellers. " + UEBLICH,
          quelle="https://d2zo35mdb530wx.cloudfront.net/_binary/UCPthyssenkruppBAMaterialsSchulte/132aa2d6-8702-4fd5-991e-c61fc5520620/S690Q_-S690QL1.8931-1.8988_01.2026.pdf"), """
        S690QL | 1.8928 | 50:690/770/14; 100:650/760/14; 150:630/710/14 |"""),
    (dict(gruppe="stahl", art="Vergütungsstahl", E=210000, nu=0.3, rho=7.85, verfahren=KNETEN, hinweis="EN 10083, vergütet. Dicke ist der maßgebende Durchmesser. " + UEBLICH), f"""
        42CrMo4 +QT    | 1.7225 | 16:900/1100/10; 40:750/1000/11; 100:650/900/12; 160:550/800/13; 250:500/750/14 | | quelle={MARKS}17225-QT-datenblatt.pdf
        25CrMo4 +QT    | 1.7218 | 16:700/900/12; 40:600/800/14; 100:450/700/14; 160:400/650/16 | | rho=7.75; quelle={SWISS}Engineering-Steel/1.7218_1.7213_de.pdf
        34CrMo4 +QT    | 1.7220 | 16:800/1000/11; 40:650/900/12; 100:550/800/14; 160:500/750/15; 250:450/700/15 | | quelle=https://www.saarstahl.com/app/uploads/2024/03/20160318093927-34CrMo4-34CrMoS4-.pdf
        34CrNiMo6 +QT  | 1.6582 | 16:1000/1200/9; 40:900/1100/10; 100:800/1000/11; 160:700/900/12; 250:600/800/13 | | rho=7.73; quelle={SWISS}Engineering-Steel/1.6582_de.pdf
        30CrNiMo8 +QT  | 1.6580 | 40:1050/1250/9; 100:900/1100/10; 160:800/1000/11; 250:700/900/12 | | rho=7.76; quelle={SWISS}Engineering-Steel/1.6580_de.pdf
        51CrV4 +QT     | 1.8159 | 16:900/1100/9; 40:800/1000/10; 100:700/900/12; 160:650/850/13; 250:600/800/13 | | quelle={MARKS}18159-datenblatt.pdf
        C45E +QT       | 1.1191 | 40:430/650/16; 100:370/630/17 | | rho=7.70; quelle={SWISS}Engineering-Steel/C45E-C45R_de.pdf
        31CrMoV9 +QT   | 1.8519 | 40:900/1100/9; 100:800/1000/10; 160:700/900/11; 250:650/850/12 | | quelle={MARKS}18519-QT-datenblatt.pdf; art=Nitrierstahl"""),
    (dict(gruppe="stahl", art="Einsatzstahl", E=210000, nu=0.3, rho=7.8, verfahren=KNETEN, werte="typisch",
          hinweis="Kern nach dem Blindhärten bei genau diesem Durchmesser, Anhaltswerte nach alter DIN 17210. Die harte Randschicht rechnet Myzel nicht mit. " + UEBLICH), f"""
        18CrNiMo7-6 (blindgehärtet) | 1.6587 | 11:835/1180/7; 30:785/1080/8; 63:685/980/8 | | quelle={SWISS}Engineering-Steel/1.6587_de.pdf
        20MnCr5 (blindgehärtet)     | 1.7147 | 11:735/1080/7; 30:685/980/8; 63:540/780/10 | | rho=7.85; quelle={MARKS}17147-datenblatt.pdf"""),
    (dict(gruppe="rostfrei", art="Nichtrostender Stahl, austenitisch", E=200000, nu=0.3, rho=7.9, verfahren=KNETEN, blatt=SWISS + "Stainless-Steel/{nr}_de.pdf",
          hinweis="EN 10088-3, lösungsgeglüht, längs, bis 160 mm. " + UEBLICH), """
        1.4301 (304)       | 1.4301 | 160:190/500/45 | bis 215
        1.4305 (303)       | 1.4305 | 160:190/500/35 | bis 230
        1.4307 (304L)      | 1.4307 | 160:175/500/45 | bis 215
        1.4401 (316)       | 1.4401 | 160:200/500/40 | bis 215 | rho=8.0
        1.4404 (316L)      | 1.4404 | 160:200/500/40 | bis 215 | rho=8.0
        1.4541 (321)       | 1.4541 | 160:190/500/40 | bis 215
        1.4571 (316Ti)     | 1.4571 | 160:200/500/40 | bis 215 | rho=8.0
        1.4539 (904L)      | 1.4539 | 160:230/530/35 | bis 230 | rho=8.0; E=195000"""),
    (dict(gruppe="rostfrei", art="Nichtrostender Stahl", E=200000, nu=0.3, rho=7.7, verfahren=KNETEN, blatt=SWISS + "Stainless-Steel/{nr}_de.pdf",
          hinweis="EN 10088-3, längs. " + UEBLICH), """
        1.4462 (Duplex)    | 1.4462 | 160:450/650/25   | | rho=7.8; art=Nichtrostender Stahl, Duplex
        1.4542 +P800 (17-4PH)  | 1.4542 | 100:520/800/18   | | rho=7.8; art=Nichtrostender Stahl, ausgehärtet
        1.4542 +P930 (17-4PH)  | 1.4542 | 100:720/930/16   | | rho=7.8; art=Nichtrostender Stahl, ausgehärtet
        1.4542 +P960 (17-4PH)  | 1.4542 | 100:790/960/12   | | rho=7.8; art=Nichtrostender Stahl, ausgehärtet
        1.4542 +P1070 (17-4PH) | 1.4542 | 100:1000/1070/10 | | rho=7.8; art=Nichtrostender Stahl, ausgehärtet
        1.4021 +QT700      | 1.4021 | 160:500/700/13   | | E=215000; art=Nichtrostender Stahl, martensitisch
        1.4021 +QT800      | 1.4021 | 160:600/800/12   | | E=215000; art=Nichtrostender Stahl, martensitisch
        1.4057 +QT800      | 1.4057 | 60:600/800/14    | | E=215000; art=Nichtrostender Stahl, martensitisch
        1.4057 +QT900      | 1.4057 | 60:700/900/12    | | E=215000; art=Nichtrostender Stahl, martensitisch
        1.4313 +QT700      | 1.4313 | 160:520/700/15   | | art=Nichtrostender Stahl, weichmartensitisch
        1.4313 +QT780      | 1.4313 | 160:620/780/15   | | art=Nichtrostender Stahl, weichmartensitisch
        1.4313 +QT900      | 1.4313 | 160:800/900/12   | | art=Nichtrostender Stahl, weichmartensitisch
        1.4418 +QT760      | 1.4418 | 160:550/760/16   | | art=Nichtrostender Stahl, weichmartensitisch
        1.4418 +QT900      | 1.4418 | 160:700/900/16   | | art=Nichtrostender Stahl, weichmartensitisch"""),
    # Aluminium
    (dict(gruppe="al", art="Aluminium, Blech und Platte", E=70000, nu=0.33, rho=2.7, verfahren=KNETEN, blatt=BIKAR + "{nr}-komplett.pdf",
          hinweis="EN 485-2, Dicke ist die Blechdicke. Beim Schmieden zählen die Werte des Schmiedestücks. " + UEBLICH), """
        EN AW-6082 T6              | 6082  | 12.5:255/300/9; 60:240/295/8; 100:240/295/7; 150:240/275/6 | 84 bis 91
        EN AW-6061 T6              | 6061  | 12.5:240/290/9; 40:240/290/8; 80:240/290/6; 100:240/290/5; 150:240/275/5 | 84 bis 88
        EN AW-7075 T6              | 7075  | 12.5:460/540/8; 25:470/540/6; 50:460/530/5; 60:440/525/4; 80:420/495/4; 100:360/460/3 | 135 bis 161 | E=72000; rho=2.8
        EN AW-7075 T7351           | 7075  | 12.5:390/475/7; 25:390/475/6; 50:390/475/5; 60:360/455/5; 80:340/440/5; 100:340/430/5 | 126 bis 140 | E=72000; rho=2.8
        EN AW-7020 T6              | 7020  | 12.5:280/350/10; 40:280/350/9; 100:270/340/8; 150:260/330/7 | 98 bis 104 | rho=2.77
        EN AW-7022 T6              | 7022  | 25:370/450/8; 50:370/450/7; 100:350/430/5; 200:330/410/3 | 121 bis 133 | rho=2.78
        EN AW-2017A T4             | 2017A | 12.5:260/390/13; 40:250/390/12; 60:245/385/12; 80:240/370/7; 120:240/360/6 | 105 bis 111 | E=72500; rho=2.8
        EN AW-2024 T3/T351         | 2024  | 12.5:290/440/13; 40:290/430/11; 80:290/420/8; 100:285/400/7 | 115 bis 124 | E=73000; rho=2.77
        EN AW-5083 O/H111          | 5083  | 6.3:125/275/15; 50:115/270/15 | 75 | E=71000; rho=2.66
        EN AW-5754 O/H111          | 5754  | 80/190/17 | | E=70500; rho=2.67"""),
    (dict(gruppe="al", art="Aluminium, Stange und Profil", E=70000, nu=0.33, rho=2.7, verfahren=KNETEN, blatt=BIKAR + "{nr}-komplett.pdf",
          hinweis="EN 755-2, gepresst, in Pressrichtung. " + UEBLICH), """
        EN AW-6082 T6 (gepresst)   | 6082  | 20:250/295/8; 150:260/310/8; 200:240/280/6 | 95
        EN AW-6060 T6 (gepresst)   | 6060  | 150:150/190/8 | 70 | E=69500
        EN AW-6060 T66 (gepresst)  | 6060  | 150:160/215/8 | 75 | E=69500
        EN AW-6061 T6 (gepresst)   | 6061  | 200:240/260/8 | 95
        EN AW-7075 T6 (gepresst)   | 7075  | 25:480/540/7; 100:500/560/7; 150:470/530/6; 200:400/470/5 | 150 | E=72000; rho=2.8
        EN AW-7075 T73 (gepresst)  | 7075  | 25:420/485/7; 75:405/475/7; 100:390/470/6; 150:360/440/6 | 135 | E=72000; rho=2.8
        EN AW-7020 T6 (gepresst)   | 7020  | 50:290/350/10; 200:275/340/10 | 110 | rho=2.77
        EN AW-7022 T6 (gepresst)   | 7022  | 80:420/490/7; 200:400/470/7 | 133 | rho=2.78
        EN AW-2007 T4 (gepresst)   | 2007  | 80:250/370/8; 200:220/340/8 | 95 | E=72500; rho=2.85
        EN AW-2017A T4 (gepresst)  | 2017A | 25:260/380/12; 75:270/400/10; 150:260/390/9; 200:240/370/8 | 105 | E=72500; rho=2.8
        EN AW-2024 T3 (gepresst)   | 2024  | 50:310/450/8; 100:300/440/8; 200:280/420/8 | 120 | E=73000; rho=2.77"""),
    (dict(gruppe="alguss", art="Aluminium, Sandguss", nu=0.33, verfahren=("sandguss", "feinguss", "fraesen3", "fraesen5"), quelle=BDG, dazu=[RHEINFELDEN], E=74000, rho=2.7,
          hinweis="EN 1706, getrennt gegossene Probestäbe. E-Modul und Dichte aus der Mitte des Bereichs, den BDG und Rheinfelden nennen."), """
        EN AC-21000 T4 (Sandguss) | AlCu4MgTi   | 200/300/5 | 90 | E=69000; rho=2.75
        EN AC-21100 T6 (Sandguss) | AlCu4Ti     | 200/300/3 | 95 | E=69000; rho=2.75
        EN AC-42000 T6 (Sandguss) | AlSi7Mg     | 180/220/1 | 75 | E=72000; rho=2.66
        EN AC-42100 T6 (Sandguss) | AlSi7Mg0,3  | 190/230/2 | 75 | E=72000; rho=2.66
        EN AC-42200 T6 (Sandguss) | AlSi7Mg0,6  | 210/250/1 | 85 | E=73000; rho=2.66
        EN AC-43000 F (Sandguss)  | AlSi10Mg(a) | 80/150/2  | 50
        EN AC-43000 T6 (Sandguss) | AlSi10Mg(a) | 180/220/1 | 75
        EN AC-43300 T6 (Sandguss) | AlSi9Mg     | 190/230/2 | 75 | E=78000; rho=2.65
        EN AC-44000 F (Sandguss)  | AlSi11      | 70/150/6  | 45 | E=73000; rho=2.64
        EN AC-44200 F (Sandguss)  | AlSi12(a)   | 70/150/5  | 50
        EN AC-44400 F (Sandguss)  | AlSi9       | 80/170/4  | 50 | E=70000; rho=2.65
        EN AC-45000 F (Sandguss)  | AlSi6Cu4    | 90/150/1  | 60
        EN AC-46200 F (Sandguss)  | AlSi8Cu3    | 90/150/1  | 60
        EN AC-51100 F (Sandguss)  | AlMg3       | 70/140/3  | 50 | E=68000; rho=2.66
        EN AC-51300 F (Sandguss)  | AlMg5       | 90/160/3  | 55 | E=68000; rho=2.63
        EN AC-71100 T1 (Sandguss) | AlZn10Si8Mg | 190/210/1 | 90 | E=77000; rho=2.85"""),
    (dict(gruppe="alguss", art="Aluminium, Kokillenguss", nu=0.33, verfahren=("kokillenguss", "fraesen3", "fraesen5"), quelle=BDG, dazu=[RHEINFELDEN], E=74000, rho=2.7,
          hinweis="EN 1706, getrennt gegossene Probestäbe. E-Modul und Dichte aus der Mitte des Bereichs, den BDG und Rheinfelden nennen."), """
        EN AC-42100 T6             | AlSi7Mg0,3   | 210/290/4   | 90 | E=72000; rho=2.66
        EN AC-42100 T64 (Kokille)  | AlSi7Mg0,3   | 180/250/8   | 80 | E=72000; rho=2.66
        EN AC-21000 T4 (Kokille)   | AlCu4MgTi    | 200/320/8   | 90 | E=69000; rho=2.75
        EN AC-21100 T6 (Kokille)   | AlCu4Ti      | 220/330/7   | 95 | E=69000; rho=2.75
        EN AC-42000 T6 (Kokille)   | AlSi7Mg      | 220/260/1   | 90 | E=72000; rho=2.66
        EN AC-42200 T64 (Kokille)  | AlSi7Mg0,6   | 210/290/6   | 90 | E=73000; rho=2.66
        EN AC-43000 T6 (Kokille)   | AlSi10Mg(a)  | 220/260/1   | 90
        EN AC-43300 T6 (Kokille)   | AlSi9Mg      | 210/290/4   | 90 | E=78000; rho=2.65
        EN AC-44000 F (Kokille)    | AlSi11       | 80/170/7    | 45 | E=73000; rho=2.64
        EN AC-44200 F (Kokille)    | AlSi12(a)    | 80/170/6    | 55
        EN AC-44400 F (Kokille)    | AlSi9        | 90/180/5    | 55 | E=70000; rho=2.65
        EN AC-45000 T4 (Kokille)   | AlSi6Cu4     | 180/270/2.5 | 85
        EN AC-45300 T4 (Kokille)   | AlSi5Cu1Mg   | 140/230/3   | 85
        EN AC-45400 T4 (Kokille)   | AlSi5Cu3     | 110/230/6   | 75
        EN AC-45500 T6 (Kokille)   | AlSi7Cu0,5Mg | 240/320/4   | 100
        EN AC-46200 F (Kokille)    | AlSi8Cu3     | 100/170/1   | 75
        EN AC-46300 F (Kokille)    | AlSi7Cu3Mg   | 100/180/1   | 80
        EN AC-46400 T6 (Kokille)   | AlSi9Cu1Mg   | 235/275/1.5 | 105
        EN AC-48000 T6 (Kokille)   | AlSi12CuNiMg | 240/280     | 100 | E=80000; rho=2.68
        EN AC-51300 F (Kokille)    | AlMg5        | 100/180/4   | 60 | E=68000; rho=2.63
        EN AC-71100 T1 (Kokille)   | AlZn10Si8Mg  | 210/260/1   | 100 | E=77000; rho=2.85"""),
    (dict(gruppe="alguss", art="Aluminium, Druckguss", nu=0.33, verfahren=("druckguss",), E=75000, rho=2.75, quelle="https://www.kippwerk.de/en/cast-aluminium", dazu=["https://www.mfgrobots.com/Article/material/metal/40752.html"],
          hinweis="EN 1706, Probestab. Im Gussstück fehlt durch Poren meist etwas."), """
        EN AC-46000 (Druckguss)     | AlSi9Cu3(Fe) | 140/240/1 | """),
    (dict(gruppe="alguss", art="Aluminium, Druckguss", nu=0.33, verfahren=("druckguss",), E=78000, rho=2.64, quelle=RHEINFELDEN,
          hinweis="Untere Grenze des Bereichs, den der Hersteller nennt. Setzt eine evakuierte Form und wenig Poren voraus."), """
        EN AC-43500 F (Druckguss)   | AlSi10MnMg   | 120/250/5  | 75
        EN AC-43500 T5 (Druckguss)  | AlSi10MnMg   | 155/275/4  | 80
        EN AC-43500 T6 (Druckguss)  | AlSi10MnMg   | 210/290/7  | 90
        EN AC-43500 T7 (Druckguss)  | AlSi10MnMg   | 120/200/15 | 60
        EN AC-44400 F (Druckguss)   | AlSi9        | 120/220/4  | 55 | E=70000; rho=2.65
        AlSi9MnMoZr F (Druckguss)   | Castasil-37  | 3:120/260/10; 5:100/230/10; 7:80/200/10 | 60 | E=71500; rho=2.69
        EN AC-51500 F (Druckguss)   | AlMg5Si2Mn   | 4:160/310/12; 6:140/250/9; 12:120/220/8 | 75 | E=75000; rho=2.63"""),
    # Magnesium
    (dict(gruppe="mg", art="Magnesium, Druckguss", nu=0.35, verfahren=("druckguss",)), """
        AZ91D (Druckguss) | | 150/230/3 | | E=44800; rho=1.81; quelle=https://www.tekogehause.de/uploads/manuali/materiali/AZ91D.pdf; hinweis=Werte des Herstellers.
        AM60B (Druckguss) | EN-MC21230 | 130/230/11 | | E=45000; rho=1.8; nu=0.29; werte=typisch; quelle=https://makeitfrom.com/material-properties/AM60B-AM60B-F-M10602-Magnesium; hinweis=Übliche Werte, nur aus zweiter Hand (makeitfrom.com). Vor dem Bauen das Datenblatt des Gießers nehmen."""),
    (dict(gruppe="mg", art="Magnesium, Knetlegierung", E=44800, nu=0.35, rho=1.77, verfahren=KNETEN, werte="typisch", quelle="https://www.azom.com/article.aspx?ArticleID=6707",
          hinweis="Übliche Werte. Unter Druck fließt AZ31 schon bei etwa 97 MPa, das prüft Myzel nicht: die zulässige Spannung entsprechend senken."), """
        AZ31B (Halbzeug) | | 200/260/15 | """),
    # Titan
    (dict(gruppe="titan", art="Titan", nu=0.34, verfahren=KNETEN, hinweis="In der Ermüdung zählt die raue Druckhaut, das liegt für bearbeitetes Titan auf der sicheren Seite. " + UEBLICH), f"""
        Ti-6Al-4V      | 3.7165 | 828/895/10 | | E=114000; rho=4.42; quelle={ZAPP}TiAl6V4-Grade5-Datenblatt.pdf
        Titan Grade 1  | 3.7025 | 200/290/30 | | E=105000; rho=4.51; quelle={ZAPP}Titan-Grade-1-4-Datenblatt.pdf
        Titan Grade 2  | 3.7035 | 270/390/22 | | E=105000; rho=4.51; quelle={ZAPP}Titan-Grade-1-4-Datenblatt.pdf
        Titan Grade 3  | 3.7055 | 350/460/18 | | E=105000; rho=4.51; quelle={ZAPP}Titan-Grade-1-4-Datenblatt.pdf
        Titan Grade 4  | 3.7065 | 410/540/16 | | E=105000; rho=4.51; quelle={ZAPP}Titan-Grade-1-4-Datenblatt.pdf"""),
    # Kupfer
    (dict(gruppe="cu", art="Kupferlegierung", nu=0.34, verfahren=SPANEN, hinweis=UEBLICH), """
        CuAl10Ni5Fe4 R680 | CW307G | 320/680/10 | | E=120000; rho=7.6; art=Aluminiumbronze; quelle=https://www.geier-metalle.de/produkte/lieferprogramm/bronzerotguss/bronzerotguss-rundstangen/cw307g-cual10ni5fe4/; dazu=https://www.gemmel-metalle.de/downloads/Legierungsbeschreibung_CuAl10Ni5Fe4.pdf
        CuSn8 R450        | CW453K | 50:280/450/26 | | E=115000; rho=8.8; art=Zinnbronze; quelle=https://www.wieland.com/en/content/download/18030/file/B12_B21_EX_DE.pdf
        CuZn39Pb3 R430    | CW614N | 220/430/10 | | E=97000; rho=8.47; art=Messing; quelle=https://metalxact.com/media/3e/8b/7b/1709212991/Werkstoffdatenblatt_CW-614N_MS58_CuZn39P3.pdf"""),
    # Metall, gedruckt
    (dict(gruppe="alsi_druck", art="Aluminium, gedruckt", E=70000, nu=0.33, rho=2.67, verfahren=("lpbf",), quelle=NIKON + "2025/11/mds5123.pdf",
          hinweis="Kleinste Werte aus Versuchen (95 % aller Teile mit 95 % Sicherheit), stehend gebaut. Der E-Modul ist der übliche Wert für Aluminiumguss."), """
        AlSi10Mg (L-PBF)              | EN AC-43000 | 240/380/2 | 125
        AlSi10Mg (L-PBF, ausgehärtet) | EN AC-43000 | 220/300/3 |
        AlSi10Mg (L-PBF, entspannt)   | EN AC-43000 | 200/310/9 | | werte=typisch; quelle=https://www.eos.info/en-us/metal-solutions/metal-materials/data-sheets/mds-eos-aluminium-alsi10mg; hinweis=90 Minuten bei 270 °C entspannt, übliche Werte."""),
    (dict(gruppe="titan", art="Titan, gedruckt", E=114000, nu=0.34, rho=4.43, verfahren=("lpbf",), quelle=NIKON + "2025/11/mds5137.pdf",
          hinweis="Kleinste Werte aus Versuchen (95 % aller Teile mit 95 % Sicherheit), Grade 23, geglüht, stehend gebaut. E-Modul wie beim Halbzeug."), """
        Ti-6Al-4V (L-PBF, geglüht) | 3.7165 | 800/990/7 | """),
    (dict(gruppe="metalldruck", art="Nichtrostender Stahl, gedruckt", E=200000, nu=0.3, rho=7.97, verfahren=("lpbf",), werte="typisch",
          quelle="https://www.eos.info/03_system-related-assets/material-related-contents/metal-materials-and-examples/metal-material-datasheet/stainlesssteel/material_datasheet_eos_stainlesssteel_316l_en_web.pdf",
          hinweis="Mittelwerte wie gebaut, stehend. E-Modul wie beim Halbzeug."), """
        1.4404 (316L, L-PBF) | 1.4404 | 470/540/54 | """),
    (dict(gruppe="metalldruck", art="Nickellegierung, gedruckt", E=200000, nu=0.29, rho=8.2, verfahren=("lpbf",), quelle=NIKON + "2024/07/mds-in718-2026-06.1-en.pdf",
          dazu=["https://www.specialmetals.com/documents/technical-bulletins/inconel/inconel-alloy-718.pdf"], hinweis="Kleinste Werte aus Versuchen (95 % aller Teile mit 95 % Sicherheit), stehend gebaut. E-Modul und Querkontraktion von Special Metals."), """
        IN718 (L-PBF)              | 2.4668 | 555/880/27  |
        IN718 (L-PBF, ausgehärtet) | 2.4668 | 955/1260/17 | | hinweis=Heiß isostatisch gepresst und ausgehärtet, stehend gebaut, kleinste Werte aus Versuchen. E-Modul und Querkontraktion von Special Metals."""),
    # Kunststoffe
    (dict(gruppe="kunststoff", art="Kunststoff, Halbzeug", nu=0.4, verfahren=SPANEN, quelle=TK_KUNST, werte="typisch",
          hinweis="Richtwerte im Kurzzeitversuch bei 23 °C, trocken. Unter Dauerlast, Wärme und Feuchte (vor allem Polyamid) bleibt deutlich weniger. " + UEBLICH), """
        PA6              | | 80/80/50   | | E=3200; rho=1.14
        PA66             | | 85/85/50   | | E=3300; rho=1.14
        POM              | | 70/70/30   | | E=3000; rho=1.41
        PET              | | 85/85/15   | | E=3000; rho=1.39
        PC               | | 65/65/80   | | E=2300; rho=1.20
        PC-GF20          | | 100/100/3.5 | | E=5500; rho=1.35
        ABS              | | 44/44/15   | | E=2400; rho=1.06
        PMMA (gegossen)  | | 75/75/5    | | E=3200; rho=1.19
        PVC-U            | | 55/55/15   | | E=3000; rho=1.40
        PP-H             | | 33/33/50   | | E=1300; rho=0.92
        PE-HD            | | 23/23/50   | | E=800; rho=0.95
        PE-UHMW          | | 17/17/50   | | E=680; rho=0.93
        PVDF             | | 55/55/30   | | E=2100; rho=1.78
        PTFE             | | 20/20/250  | | E=750; rho=2.20
        PEEK             | | 100/100/25 | | E=3900; rho=1.32
        PEI              | | 105/105/60 | | E=2900; rho=1.27
        PPS              | | 75/75/3    | | E=3300; rho=1.34
        PSU              | | 80/80/15   | | E=2600; rho=1.24"""),
    (dict(gruppe="kunststoff", art="Kunststoff, faserverstärkt", nu=0.4, verfahren=SPANEN, quelle="https://cdn.techpilot.com/public/10004/documents/dce24efd-4e56-43bd-af02-a91dbb4b44ba/whm-werkstoffdatenblaetter_kunststoffhalbzeuge.pdf", werte="typisch",
          hinweis="Richtwerte im Kurzzeitversuch bei 23 °C, trocken. Unter Dauerlast, Wärme und Feuchte bleibt deutlich weniger. " + UEBLICH), """
        PA6-GF30         | | 98/98/5    | | E=5700; rho=1.36
        PA66-GF30        | | 91/91/14   | | E=5500; rho=1.34
        POM-GF25         | | 51/51/12   | | E=4200; rho=1.59
        PEEK-GF30        | | 113/113/5  | | E=6300; rho=1.53
        PEEK-CF30        | | 112/112/10 | | E=6000; rho=1.38"""),
    (dict(gruppe="pa12", art="Kunststoff, lasergesintert", nu=0.4, verfahren=("sls",), quelle="https://pro.sculpteo.com/media/data/faq/pa2200-datasheet.pdf",
          hinweis="Untere Grenze der angegebenen Streuung. Das Datenblatt nennt keine Streckgrenze, dort steht die Zugfestigkeit. " + UEBLICH), """
        PA12 (SLS)       | PA2200  | 42/42/15   | | E=1550; rho=0.93"""),
    (dict(gruppe="kunststoff", art="Kunststoff, lasergesintert", nu=0.4, verfahren=("sls",), werte="typisch",
          hinweis="Schwächste Richtung (senkrecht zu den Schichten). Das Datenblatt nennt keine Streckgrenze, dort steht die Zugfestigkeit. " + UEBLICH), """
        PA11 (SLS)       | PA1101    | 48/48/15 | | E=1650; rho=1.03; quelle=https://www.eos.info/polymer-solutions/polymer-materials/data-sheets/mds-pa-1101
        PA12-GF (SLS)    | PA3200 GF | 47/47/5.5 | | E=2500; rho=1.22; quelle=https://www.eos.info/polymer-solutions/polymer-materials/data-sheets/mds-pa-3200-gf"""),
    (dict(gruppe="kunststoff", art="Kunststoff, Filamentdruck", nu=0.4, verfahren=("fdm",), werte="typisch",
          hinweis="Festigkeit zwischen den Schichten (Z), voll gefüllt gedruckt. In der Schichtebene hält das Teil etwa das Doppelte, gerechnet wird mit der schwachen Richtung. " + UEBLICH), f"""
        PLA (FDM)        | | 33/33 | | E=3070; rho=1.24; quelle={ULTIMAKER}PLA/Ultimaker-PLA-TDS-v5.00.pdf
        ABS (FDM)        | | 19/19 | | E=1690; rho=1.10; quelle={ULTIMAKER}ABS/Ultimaker-ABS-TDS-v5.00.pdf
        PETG (FDM)       | | 19/19 | | E=1710; rho=1.27; quelle={ULTIMAKER}PETG/Ultimaker-PETG-TDS-v1.00.pdf
        PA (FDM)         | | 23/23 | | E=2300; rho=1.14; quelle={ULTIMAKER}NYLON/Ultimaker-Nylon-TDS-v5.00.pdf; art=Polyamid, Filamentdruck"""),
]

# Einkaufspreise in €/kg ohne Steuer, Stand 2026: (Muster auf "Gruppe Name (Art)", Preis, Lieferform und Beleg). Der erste Treffer gilt.
# DFMA = Kostenleitfäden von Boothroyd Dewhurst (dfma.com/resources, in $/lb, umgerechnet mit 1,1225 $/€), übrige Quellen in kosten.py.
# "Eurostat mal 1,4" = mittlerer Einfuhrpreis nach Deutschland 2025 (Datensatz DS-045409, Wert durch Menge je Warennummer), dazu 40 % für Lager, Zuschnitt und kleine Mengen.
# Der Aufschlag folgt aus den Sorten, bei denen beide Preise bekannt sind: EN AW-6082 5,40 gegen 3,92 €/kg, 42CrMo4 2,10 gegen 1,05 (gewalzt) bis 1,62 (blank).
# Warennummern: 7604 29 10 Aluminium 3,92; 7214 99, 7208 51 Baustahl 0,75 bis 0,84; 7225 40 40 legiertes Blech 1,16; 7222 rostfreie Stäbe 3,0 (unter 2,5 % Ni), 3,9 bis 4,2 (darüber), geschmiedet 5,04;
#   8104 90 Magnesium 10,61; 7407 21 10 Messing 5,69; 7407 29 Bronze 14,37; 3916 90 10 Stäbe aus PA, POM, PET, PC 8,35; 3916 10 PE 5,57; 3916 20 PVC 3,40; 3920 20 80 PP 3,36; 3920 51 PMMA 4,82; 3904 61 PTFE 12,42; 3904 69 80 PVDF 23,05.
# Legierungszuschläge für Stahl: Swiss Steel, Juli 2026, €/t: 42CrMo4 185, 34CrNiMo6 556, 18CrNiMo7-6 485, 31CrMoV9 236, 51CrV4 67, 20MnCr5 50.
# "Schätzung" heißt: keine Quelle gefunden, Preis zwischen belegte Nachbarn gelegt. Vor einer Bestellung ersetzt ihn das Angebot.
SCHMELZE, STAB, PULVER, FILAMENT = "Schmelze", "Stab und Platte", "Pulver", "Filament"
PREISBELEG = {"Eurostat": "https://ec.europa.eu/eurostat/databrowser/view/ds-045409/", "Boothroyd": "https://www.dfma.com/resources/dfma-guides.asp", "RFQdecoder": "https://rfqdecoder.com/", "Speedy": "https://www.speedymetals.com/t-jun26newsletter.aspx",
              "Legierungszuschlag": "https://swisssteel-group.com/content-media/documents/Steeltec/Secure-area-Steeltec/July/Zuschlaege_Surcharges-07_2026.pdf", "HonTitan": "https://hontitan.com/titanium-price-2026-market/",
              "Simpson": "https://openstax.org/books/additive-manufacturing-essentials/pages/8-3-the-business-case-definitions-and-considerations", "MakerVerse": "https://www.makerverse.com/resources/3d-printing/metal-powder-costs-3d-printing/",
              "Formlabs": "https://formlabs.com/eu/white-papers/calculating-sls-cost-per-part/", "3DMag": "https://www.3dmag.com/de/3d-drucker/was-kostet-filament-fuer-3d-drucker/", "JLC3DP": "https://jlc3dp.com/blog/peek-price-per-kg", "Curbell": "https://www.curbellplastics.com/product/w02-01462/"}
HANDEL, ZUSCHLAG = "Eurostat mal 1,4", "42CrMo4 plus Unterschied im Legierungszuschlag"
PREISE = [
    (r"gjs .*ADI", 2.4, f"{SCHMELZE}, Schätzung"), (r"^gjs", 1.8, f"{SCHMELZE}, Boothroyd Dewhurst"), (r"^gjl", 1.2, f"{SCHMELZE}, Boothroyd Dewhurst"), (r"^gjm", 1.6, f"{SCHMELZE}, Schätzung"),
    (r"stahlguss .*1\.4(470|469|517)", 13.0, f"{SCHMELZE}, Boothroyd Dewhurst"), (r"stahlguss .*1\.4(408|409|581)", 8.0, f"{SCHMELZE}, Boothroyd Dewhurst"), (r"stahlguss .*Nichtrostend", 6.5, f"{SCHMELZE}, Boothroyd Dewhurst"),
    (r"stahlguss GX", 5.5, f"{SCHMELZE}, Boothroyd Dewhurst"), (r"stahlguss .*Ni", 3.8, f"{SCHMELZE}, Boothroyd Dewhurst"), (r"stahlguss .*(Cr|Feinguss)", 3.2, f"{SCHMELZE}, Boothroyd Dewhurst"), (r"^stahlguss", 2.7, f"{SCHMELZE}, Boothroyd Dewhurst"),
    (r"alguss .*Druckguss", 2.6, f"{SCHMELZE}, Boothroyd Dewhurst"), (r"^alguss", 3.3, f"{SCHMELZE}, Boothroyd Dewhurst"), (r"mg .*Druckguss", 3.5, f"{SCHMELZE}, Boothroyd Dewhurst"), (r"^mg", 15.0, f"{STAB}, {HANDEL}"),
    (r"stahl (42CrMo4|34CrMo4|25CrMo4)", 2.1, f"{STAB}, Händlerpreise 1,70 bis 2,63"), (r"stahl S690", 1.6, f"{STAB}, {HANDEL}"), (r"stahl (S\d|C45)", 1.2, f"{STAB}, {HANDEL}"),
    (r"stahl (34CrNiMo6|30CrNiMo8)", 2.6, f"{STAB}, {ZUSCHLAG}"), (r"stahl 18CrNiMo7", 2.5, f"{STAB}, {ZUSCHLAG}"), (r"stahl 31CrMoV9", 2.2, f"{STAB}, {ZUSCHLAG}"), (r"^stahl", 1.9, f"{STAB}, {ZUSCHLAG}"),
    (r"rostfrei 1\.4539", 12.0, f"{STAB}, 1.4404 plus Nickel und Molybdän nach Eurostat"), (r"rostfrei 1\.4(401|404|571)", 7.7, f"{STAB}, Legierungszuschlag 4,10 und Grundpreis, mal 1,4"), (r"rostfrei 1\.4(462|542)", 7.0, f"{STAB}, {HANDEL}, geschmiedet"),
    (r"rostfrei 1\.4(313|418)", 5.5, f"{STAB}, {HANDEL}"), (r"rostfrei 1\.40", 4.2, f"{STAB}, {HANDEL}"), (r"^rostfrei", 5.3, f"{STAB}, Legierungszuschlag 2,30 und Grundpreis, mal 1,4"),
    (r"al .*-7(075|022)", 6.6, f"{STAB}, Speedy Metals, 2,96 bis 3,93 $/lb"), (r"al .*-20", 6.7, f"{STAB}, Speedy Metals, 3,06 bis 3,93 $/lb"), (r"al .*-6082", 5.4, f"{STAB}, RFQdecoder"), (r"^al ", 5.5, f"{STAB}, {HANDEL}"),
    (r"titan .*L-PBF", 330.0, f"{PULVER}, Simpson, 250 bis 500 $"), (r"titan Ti-6", 45.0, f"{STAB}, HonTitan, 15 bis 66 $, Eurostat 41,5"), (r"^titan", 25.0, f"{STAB}, HonTitan, ab 18 $"),
    (r"cu CuZn", 8.0, f"{STAB}, {HANDEL}"), (r"^cu", 20.0, f"{STAB}, {HANDEL}"),
    (r"^alsi_druck", 85.0, f"{PULVER}, MakerVerse, 60 bis 115"), (r"metalldruck IN718", 450.0, f"{PULVER}, MakerVerse, 350 bis 700"), (r"^metalldruck", 85.0, f"{PULVER}, MakerVerse, 60 bis 115"),
    (r"(pa12|kunststoff) .*SLS", 75.0, f"{PULVER}, Formlabs, 45 bis 100 $"), (r"kunststoff PA .*FDM", 90.0, f"{FILAMENT}, 3DMag, rund 100 $"), (r"kunststoff .*FDM", 25.0, f"{FILAMENT}, 3DMag, 20 bis 52 $"),
    (r"kunststoff PEEK-CF", 210.0, f"{STAB}, PEEK plus 20 bis 40 %, JLC3DP"), (r"kunststoff PEEK", 165.0, f"{STAB}, Granulat 80 bis 150 $ (JLC3DP), Stab 296 $ (Curbell)"), (r"kunststoff PEI", 45.0, f"{STAB}, Schätzung"),
    (r"kunststoff PVDF", 40.0, f"{STAB}, {HANDEL}, Granulat plus Umformen"), (r"kunststoff (PPS|PSU)", 37.0, f"{STAB}, Schätzung"), (r"kunststoff PTFE", 25.0, f"{STAB}, {HANDEL}, Granulat plus Umformen"),
    (r"kunststoff PMMA", 6.7, f"{STAB}, {HANDEL}"), (r"kunststoff PE-", 7.8, f"{STAB}, {HANDEL}"), (r"kunststoff (PVC|PP)", 4.8, f"{STAB}, {HANDEL}"), (r"kunststoff ABS", 8.0, f"{STAB}, Schätzung"),
    (r"^kunststoff", 12.0, f"{STAB}, {HANDEL}")]
