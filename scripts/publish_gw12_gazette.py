import os
import sys
import django
from django.utils import timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fpl_boys.settings')
django.setup()

from league.models import Gameweek, Member
from league.services.payout_engine import calculate_gameweek_payouts
from news.models import RoastEdition, ManagerRoastItem
from news.services.roast_engine import ensure_news_tables_exist
from news.services.gazette_storage import export_edition_to_disk


def publish_gw12():
    ensure_news_tables_exist()
    gw = Gameweek.objects.get(number=12)

    # Ensure canonical payout calculation matches Payment ledger:
    # Pos 1: Benn Mwangi (58 net) -> Ineligible (Ksh. 50 short after GW11 fine)
    # Pos 2: Marvin Owino (56 net, 60 gross -4) -> Ksh. 250.00
    # Pos 3: Bright Ottore (55 net) -> Ksh. 166.67 (Ksh. 167 displayed)
    # Tied Pos 4: Aron Mangati (53 net, 57 gross -4) -> Ksh. 41.67 (Ksh. 42 displayed)
    # Tied Pos 4: Renny Muragu (53 net, 57 gross -4) -> Ksh. 41.67 (Ksh. 42 displayed)
    calculate_gameweek_payouts(gw)

    headline = (
        "DECEMBER HEIST: BENN WINS ON 58 & LOSES KSH. 250 TO DON BOSCO OVER KSH. 50, "
        "SAMUEL COMMITS -12 SUICIDE TO LAST, & CHRIS HITS 10-PEAT DEBT!"
    )
    subheadline = (
        "Issue #12 December Kickoff: Odysseus Reign forfeits 1st-place gold over a Ksh. 50 fine; "
        "Pastor Marvin's Bench Boost collects a 3rd inherited jackpot; Bright hits #152k global; "
        "Marve wastes Free Hit on 44 pts; mambaaa crocodile remains six weeks in arrears."
    )

    chief_editor = "The League Scribe & Chief Banter Executioner"
    weather_report = (
        "Chilly December winds at the top, pouring M-Pesa rain over Church of Don Bosco, "
        "and a Category-5 -12 hurricane flattening maggry shiners fc into 10th place."
    )

    editorial_lead = (
        "Welcome to December, gentlemen—the festive countdown is officially on, and Gameweek 12 opened the holiday month with a robbery more brazen than the Grinch stealing Christmas! "
        "At the top of the pitch, Benn Mwangi ('Odysseus Reign') roared back from 8th place with a +30-point surge to conquer 1st place on 58 net points... ONLY TO HAVE THE ENTIRE KSH. 250.00 CHAMPIONSHIP JACKPOT CONFISCATED OVER FIFTY SHILLINGS! "
        "Because Benn paid 30 minutes late in GW 11, his pre-GW 12 Ksh. 150 M-Pesa transfer first settled his Ksh. 50 GW 11 late fine, leaving him Ksh. 50 short at kickoff—and costing Odysseus Ksh. 250 in hard cash! "
        "Standing beneath the falling money tree with his collection basket wide open was Father Marvin Owino ('Church of Don Bosco'), who activated his BENCH BOOST chip (60 gross, -4 hit = 56 net) and happily pocketed the confiscated Ksh. 250.00 jackpot—his THIRD inherited first-place payday in five weeks (Chris GW8, Dennis GW10, Benn GW12)! "
        "Bright Ottore ('Phill Me In FC') shrugged off captaining Nicolas Jackson (4 pts) and benching 19 points to claim 2nd-place cash (Ksh. 166.67 / Ksh. 167), storm to #152,031 in the world, and move 80 points clear at the top of the season table! "
        "Meanwhile, tied in 4th on 53 net points, Aron Mangati ('Arons') vaulted 5 places with a ruthless 5-transfer overhaul and Renny Muragu ('The Young Ones') captained 20-point Marcus Tavernier to split the 3rd-place bronze pot (Ksh. 41.67 / Ksh. 42 each). "
        "At the bottom of the league, sheer madness unfolded: Marve Mathingu ('Marve of the Match') burned his FREE HIT chip only to score 44 points, sell Haaland (9p), and bench 14-point Kristoffer Ajer; "
        "and Samuel Wambua ('maggry shiners fc') detonated a season-record MINUS TWELVE (-12) HIT—selling Erling Haaland to captain Nicolas Jackson while benching both his new hit signings Florian Wirtz (7p) and James Trafford (7p)—to plummet 7 places from 3rd to DEAD LAST on 26 net points! "
        "To top off the December circus, Erick Muchira's Swahili river crocodile ('mambaaa') hit 6 consecutive weeks in default (Ksh. 1,200 overdue), Torque Dennis stalled on an eerie 666 season points, and King Chris ('The_Painter..') celebrated his HISTORIC 10-PEAT OF LATE FINES (all 12 weeks unpaid, Ksh. 2,300 owed)!"
    )

    marvin = Member.objects.filter(manager_name__icontains="Marvin").first()
    samuel = Member.objects.filter(manager_name__icontains="Samuel").first()

    king = marvin
    king_reason = (
        "Father Marvin Owino ('Church of Don Bosco') orchestrated a divine Bench Boost sermon! "
        "Even with captain Alexander Isak returning 4 points, Marvin's three transfers (Van Hecke 7p, Wirtz 7p, Petrovic 2p) yielded a +9 net swing over a -4 hit for a league-high 60 gross points (56 net)—before Benn Mwangi's Ksh. 50 shortfall poured another Ksh. 250.00 miracle straight into the Don Bosco offering plate, pushing Marvin to Ksh. 1,250.01 in season winnings!"
    )

    clown = samuel
    clown_reason = (
        "A HISTORIC -12 SELF-DESTRUCTION! Fresh off bronze prize cash in GW 11, Samuel Wambua ('maggry shiners fc') took a season-high MINUS TWELVE (-12) transfer hit across 4 transfers: "
        "he SOLD Erling Haaland (9p) to buy and captain Nicolas Jackson (4p total), SOLD Kevin Schade (6p), and spent hits to sign Florian Wirtz (7p) and Leeds goalkeeper James Trafford (7p)... ONLY TO BENCH BOTH WIRTZ AND TRAFFORD inside a 19-point bench wasteland! "
        "His 38 gross collapsed to 26 net points, sending maggry shiners tumbling 7 spots from 3rd to dead last (10th)!"
    )

    quote_of_the_week = (
        "\"I finally got my ship back to number one after thirty points of climbing, "
        "and you're telling me fifty shillings from last week just donated my Ksh. 250 prize to Don Bosco?\" — Benn Mwangi"
    )
    quote_author = "Benn Mwangi (Odysseus Reign & Voluntary Parish Benefactor)"

    defaulter_roast = (
        "🚨 TREASURY WALL OF SHAME (GW 12 — FOUR SHACKLED DEFAULTERS): December arrives with four managers firmly chained to the Treasury Radiator! "
        "1. Benn Mwangi ('Odysseus Reign'): THE KSH. 50 TRAGEDY! Paid Ksh. 33.33 thirty minutes late in GW 11, then saw Ksh. 50 of his pre-GW 12 Ksh. 150 deposit eaten by the GW 11 fine—leaving him Ksh. 50 short at kickoff (Ksh. 100 overdue) and forfeiting a Ksh. 250.00 first-place jackpot straight to Marvin! "
        "2. King Chris ('The_Painter..'): DOUBLE-DIGIT IMMORTALITY—THE 10-PEAT OF LATE FINES! Unpaid for ALL 12 GAMEWEEKS since kickoff (10 straight fined GWs from GW 3–GW 12) for a staggering Ksh. 2,300.00 overdue balance and Ksh. 0.00 prizes won! His 9-month debt baby is already demanding December school fees! "
        "3. Erick Muchira ('mambaaa'): SIX CONSECUTIVE WEEKS IN DEFAULT (GW 7–GW 12)! The Swahili crocodile is rotting in the mudbanks with Ksh. 1,200.00 overdue and zero shillings won all season! "
        "4. Torque Dennis ('DenniSkills'): Overdue across 8 straight weeks since GW 5 (Ksh. 1,500.00 owed on the ledger), drifting in 9th place on an appropriately cursed 666 season points! "
        "Pay your balances before Christmas hits full swing—three times now, defaulters on 1st place have personally financed Pastor Marvin's goat stew!"
    )

    transfer_hit_roast = (
        "💥 THE -12 HARA-KIRI, FREE HIT HORROR & THE NICOLAS JACKSON CULT: "
        "Gameweek 12 was a tactical insane asylum! Samuel Wambua detonated a league-record -12 hit (selling 9-pt Haaland to captain 4-pt Nicolas Jackson while benching his newly purchased 7-pt Wirtz and 7-pt Trafford on a 19-point bench!). "
        "Marve Mathingu activated his priceless FREE HIT chip, sold Haaland (9p) for Isak (2p), bought Declan Rice (0 mins), and BENCHED 14-point Brentford defender Kristoffer Ajer (scoring 15 bench points and just 44 total to finish 8th behind seven chipless teams!). "
        "Torque Dennis paid -4 to sell Nottingham Forest brace hero Morgan Gibbs-White (13 pts!) for 7-pt Wirtz while benching 10-pt Lewis Hall! "
        "Even brighter minds caught the Nicolas Jackson virus: FOUR MANAGERS (Bright, Aron, Dennis, Samuel) handed the armband to Villa's Nicolas Jackson (2 x 2 = 4 pts) against Ipswich while Erling Haaland netted 9 pts (18p cap) at Arsenal and Renny's differential captain Marcus Tavernier exploded for 20 pts (10 x 2)! "
        "Meanwhile on the bench: Bright wasted 19 pts (Manzambi 9p, Kinsky 6p), Samuel wasted 19 pts, Benn committed his 5th straight felony benching Calvert-Lewin (7p) plus Leif Davis (9p = 16 pts wasted), Renny wasted 15 pts (Davis 9p, Kinsky 6p), Marve wasted 15 pts (Ajer 14p!), and Dennis wasted 12 pts (Hall 10p)!"
    )

    classifieds = [
        {
            'title': "CHURCH ANNOUNCEMENT: Don Bosco Expands Tithe Collection",
            'desc': "Church of Don Bosco thanks King Chris (GW8), Torque Dennis (GW10), and newest donor Benn Mwangi (GW12) for donating Ksh. 750 in forfeited 1st-place jackpots over five weeks. Free blessing receipts at the altar.",
            'contact': "Parish Treasury — Church of Don Bosco"
        },
        {
            'title': "LOST & FOUND: Erling Haaland & 19 Bench Points",
            'desc': "Urgently seeking Erling Haaland (9p), Florian Wirtz (7p), and James Trafford (7p) after they were abandoned by Samuel Wambua during a reckless -12 hit rampage. Reward: 10th-place wooden spoon.",
            'contact': "Call 0800-MAGGRY-UNSHINED"
        },
        {
            'title': "FOR SALE: Free Hit Chip (44-Pt Edition)",
            'desc': "Barely effective Free Hit service used by Marve of the Match. Comes with Kristoffer Ajer (14p) locked safely on the bench, Declan Rice (0 mins), and Erling Haaland (9p) sold right before kickoff.",
            'contact': "Marve Tactical Salvage Yard"
        },
        {
            'title': "MILESTONE PARTY: King Chris's Ksh. 2,300 Debt Anniversary",
            'desc': "Celebrate 12 straight unpaid weeks and 10 consecutive fined gameweeks! Free tap water for guests; Chris cannot afford sodas until late balances are settled.",
            'contact': "The_Painter.. Arrears Museum"
        }
    ]

    edition, _ = RoastEdition.objects.update_or_create(
        gameweek=gw,
        defaults={
            'edition_number': 12,
            'headline': headline[:255],
            'subheadline': subheadline[:300],
            'publish_date': timezone.now(),
            'chief_editor': chief_editor[:120],
            'weather_report': weather_report[:200],
            'editorial_lead': editorial_lead,
            'clown_of_the_week': clown,
            'clown_reason': clown_reason,
            'king_of_the_week': king,
            'king_reason': king_reason,
            'quote_of_the_week': quote_of_the_week,
            'quote_author': quote_author[:120],
            'defaulter_roast': defaulter_roast,
            'transfer_hit_roast': transfer_hit_roast,
            'classified_ads': classifieds,
            'is_published': True,
        }
    )

    edition.manager_roasts.all().delete()

    roasts_data = [
        {
            'name_match': 'Benn',
            'rank': 1,
            'net_pts': 58,
            'badge': '🚨 1ST (FORFEITED KSH. 250 OVER 50/-!)',
            'title': "Benn Mwangi - 'Odysseus Reign' Conquers 1st on 58 Pts, Then Drops Ksh. 250 Over a Ksh. 50 Fine!",
            'body': (
                "PURE GREEK TRAGEDY AT ODYSSEUS REIGN! After sinking to 8th last week, Odysseus repaired his hull, stormed +7 places to 1st on the pitch with 58 net points, captained Erling Haaland (18p), and rode Lewis Hall (10p), Manzambi (9p), Evanilson (7p), and Kevin Schade (6p off Brentford's bench in their 4-0 thrashing of Man United). "
                "He beat Marvin Owino by two points—and didn't even need the 16 points he left rotting on his bench (where Dominic Calvert-Lewin scored 7p for Leeds and suffered his FIFTH CONSECUTIVE WEEK of Benn's bench bullying alongside 9-pt Leif Davis)! "
                "SO WHY DOES HIS PRIZE COLUMN READ 'INELIGIBLE'?! Because Benn paid Ksh. 33.33 thirty minutes late in GW 11, incurring a Ksh. 50 fine—so when he dropped Ksh. 150 before GW 12 kickoff, Ksh. 50 went straight to clear GW 11, leaving him Ksh. 50 SHORT for GW 12! "
                "That 50-bob shortfall triggered another fine, quarantined Odysseus in default, and handed Ksh. 250.00 straight into Don Bosco's altar!"
            ),
            'verdict': "Verdict: On-Pitch Champion, Financial Shipwreck (Lost Ksh. 250 Over Ksh. 50)",
        },
        {
            'name_match': 'Marvin',
            'rank': 2,
            'net_pts': 56,
            'badge': '👑 2ND / BANKED KSH. 250 JACKPOT!',
            'title': "Marvin Owino - 'Church of Don Bosco' Bench Boosts to 56 Net & Pockets 3rd Inherited Ksh. 250!",
            'body': (
                "SOMEONE CHECK THE VAULTS AT CHURCH OF DON BOSCO FOR MAGNETS! For the THIRD TIME in five weeks—Chris in GW 8, Dennis in GW 10, and now Benn in GW 12—a defaulting manager won on the pitch only to wire Ksh. 250.00 directly into Pastor Marvin's parish treasury! "
                "On the grass, Marvin deployed his BENCH BOOST chip and played smart market chess over a -4 hit: he swapped Dedić (1p) for Spurs' Van Hecke (7p), Dúbravka (0p) for Petrović (2p), and Cole Palmer (2p) for Liverpool's Florian Wirtz (7p), banking a +9 net upgrade! "
                "Add Marcus Tavernier (10p), Haaland (9p), Fulham's Josh King (6p), and Alisson (3p), and Marvin's 60 gross points survived even the baffling decision to captain 2-point Alexander Isak (4p total)! "
                "56 net points puts Don Bosco on 703 season points (2nd overall) and a staggering Ksh. 1,250.01 in total prize earnings!"
            ),
            'verdict': "Verdict: Bench Boost Jackpot & Patron Saint of Inherited Defaulter Cash (Ksh. 250.00)",
        },
        {
            'name_match': 'Bright',
            'rank': 3,
            'net_pts': 55,
            'badge': '🥈 2ND CASH (KSH. 167) & #152K GLOBAL',
            'title': "Bright Ottore - 'Phill Me In FC' Captained 4-Pt Jackson, Benched 19 Pts & STILL Won Ksh. 167!",
            'body': (
                "It must be exhausting winning money even when you actively try to sabotage yourself! Bright Ottore's 'Phill Me In FC' is sitting at #152,031 IN THE ENTIRE WORLD with an 80-point lead at the top of the mini-league (783 pts overall), yet Bright spent GW 12 testing how many errors he can survive and still get paid: "
                "1) He snubbed Haaland (9p) and captained Aston Villa's Nicolas Jackson for 4 miserable points (2 x 2). "
                "2) He left NINETEEN POINTS (19 pts) gathering dust on his bench (Villa's Manzambi 9p, Spurs keeper Kinský 6p, M.Sangaré 3p, Vuskovic 1p) while Arsenal's Calafiori got booked for 0p and Gabriel managed 1p! "
                "Yet Marcus Tavernier (10p), Haaland (9p), Van Hecke (7p), Wirtz (7p), and Evanilson (7p) dragged him to 55 points—securing his FOURTH CONSECUTIVE PAYOUT and Ksh. 166.67 (Ksh. 167 displayed) to hit Ksh. 1,416.67 in season loot!"
            ),
            'verdict': "Verdict: Unstoppable Gravy Train Printing Money Through 19-Pt Bench Error (Ksh. 167)",
        },
        {
            'name_match': 'Aron',
            'rank': 4,
            'net_pts': 53,
            'badge': '🥉 T-4TH (+5 CLIMB) — SPLIT KSH. 42',
            'title': "Aron Mangati - 'Arons' Surges +5 Places on 5-Transfer Overhaul to Split Bronze Cash!",
            'body': (
                "NOW THAT IS HOW YOU ANSWER THE CRITICS! After freezing on 26 points in 9th place last week, Aron turned 'Arons' upside down with a sweeping 5-transfer surgery that cost him only a -4 hit: "
                "out went deadwood Cherki (0p), Grealish (1p), Christie (1p), Tarkowski (0p), and Donnarumma (1p); in marched Wirtz (7p), Belloumi (3p), Marcus Tavernier (10p), Van Hecke (7p), and Alisson (3p)—plus Aron FINALLY unchained Dominic Calvert-Lewin (7p) off his bench! "
                "Net points more than DOUBLED from 26 to 53 (+27 swing, flying +5 places up the table)! Only one curse stopped Aron from snatching the Ksh. 250 crown all for himself: he captained Nicolas Jackson for 4 points instead of Haaland (9p) or Tavernier (10p)! "
                "Still, sharing 3rd-place bronze for Ksh. 41.67 (Ksh. 42) tastes a whole lot sweeter than last week's cold porridge!"
            ),
            'verdict': "Verdict: Brilliant +5 Resurrection Slightly Capped by Jackson Captaincy (Ksh. 42)",
        },
        {
            'name_match': 'Renny',
            'rank': 4,
            'net_pts': 53,
            'badge': '🥉 T-4TH (CAP TAVERNIER 20P) — KSH. 42',
            'title': "Renny Muragu - 'The Young Ones' Captained 20-Pt Tavernier, Benched 15 Pts & Split Bronze!",
            'body': (
                "The fearless kindergarten squad at 'The Young Ones' refuses to follow the crowd! For the second week in a row, Renny went full rogue without Haaland and struck captaincy gold: handing the armband to Bournemouth's Marcus Tavernier for a league-best 20 POINTS (10 x 2) in their 2-1 win at Fulham! "
                "His -4 transfer gamble paid off handsomely too—dumping non-playing Gakpo (0p) and Tarkowski (0p) for Wirtz (7p) and James Hill (4p) (+7 net gain), alongside Harvey Barnes's 9-pointer in Newcastle's 1-0 win at Brighton and Evanilson (7p). "
                "If only the toddlers hadn't left 15 points on the bench (Ipswich goalscorer Leif Davis 9p and Spurs keeper Kinský 6p) while Arsenal's Calafiori served up a 45-minute yellow card (0p), Renny would have taken 1st-place cash outright! "
                "Still, back-to-back payouts put The Young Ones on 700 total points—just 3 points behind 2nd-place Marvin!"
            ),
            'verdict': "Verdict: Fearless 20-Pt Differential Captaincy Keeps Youth Movement Cash-Flowing (Ksh. 42)",
        },
        {
            'name_match': 'Erick',
            'rank': 6,
            'net_pts': 49,
            'badge': '🐊 6TH (6-WEEK UNPAID CROCODILE - 1.2K)',
            'title': "Erick Muchira - 'mambaaa' Crocodile Benches Tarkowski, Caps 14-Pt DCL, & Owes Ksh. 1,200!",
            'body': (
                "A small round of applause on the pitch—and a loud splash of shame in the river! First the football: Erick's Swahili crocodile ('mambaaa') finally stopped chewing on glass! He wisely benched injured James Tarkowski (0p), gave the captain's armband to Leeds's Dominic Calvert-Lewin (7 x 2 = 14 pts), and got returns from Tavernier (10p), Haaland (9p), and Jayden Bogle (5p) to climb 17 points to 49 in 6th place! "
                "Unfortunately, Man Utd's 0-4 ambush by Brentford left Mbeumo on 1p, Calafiori hit 0p, and Jackson/Palmer gave 2p each. "
                "More embarrassingly: THIS IS ERICK'S SIXTH CONSECUTIVE GAMEWEEK IN DEFAULT (GW 7–GW 12), owing Ksh. 1,200.00 with Ksh. 0.00 won all season! "
                "Six weeks of an apex river predator basking in the reeds with zero cash and a massive unpaid M-Pesa tab!"
            ),
            'verdict': "Verdict: Respectable 14-Pt Captaincy, Yet Still a Toothless 6-Week Debtor (Ksh. 1,200 Owed)",
        },
        {
            'name_match': 'Chris',
            'rank': 7,
            'net_pts': 47,
            'badge': '🤡 7TH (HISTORIC 10-PEAT FINES - 2.3K)',
            'title': "King Chris - 'The_Painter..' Unlocks Immortal 10-Peat of Late Fines & Ksh. 2,300 Overdue!",
            'body': (
                "SOUND THE GOLDEN TRUMPETS FOR FINANCIAL IMMORTALITY! Having already delivered his 9-month debt baby last week, King Chris ('The_Painter..') has now unlocked the HISTORIC 10-PEAT OF CONSECUTIVE LATE FINES (GW 3 through GW 12)—AND HAS PAID ZERO ACROSS ALL TWELVE GAMEWEEKS OF THE SEASON! "
                "That ledger now reads an eye-watering Ksh. 2,300.00 in arrears and Ksh. 0.00 in prize earnings! "
                "On the grass, Chris painted a half-finished mural: Haaland (18p captain), Lewis Hall (10p), and Tavernier (10p) combined for 38 points between three men—leaving the other EIGHT players in his starting XI to scrape together NINE TOTAL POINTS (Calafiori 0p, Egan 0p, Kostoulas 0p, Mbeumo 1p, Isak 2p, Rogers 2p, Raya 2p, Gomez 2p)! "
                "At this rate, The_Painter.. can't afford turpentine, let alone league dues!"
            ),
            'verdict': "Verdict: Immortal 10-Peat of Fines & 12-Week Unpaid Record Holder (Ksh. 2,300 Overdue)",
        },
        {
            'name_match': 'Marve',
            'rank': 8,
            'net_pts': 44,
            'badge': '📉 8TH (FREE HIT FOR 44P & BENCHED 14P!)',
            'title': "Marve Mathingu - 'Marve of the Match' Burns Free Hit Chip, Sells Haaland & Benches 14-Pt Ajer!",
            'body': (
                "CALL THE FPL POLICE IMMEDIATELY—WE JUST WITNESSED ARSON WITH A FREE HIT CHIP! "
                "You get ONE Free Hit all season to hand-pick an unstoppable dream XI for a single weekend. Here is how Marve used his golden ticket: "
                "1) He voluntarily SOLD Erling Haaland (9 pts) to bring in Alexander Isak (2 pts)! "
                "2) He brought in Declan Rice, who played ZERO MINUTES (0p)! "
                "3) He had the genius foresight to pick Brentford defender Kristoffer Ajer (14 PTS: goal + clean sheet in their 4-0 rout of Man Utd)... AND PUT AJER ON HIS BENCH while starting 1-pt Tyrick Mitchell and 2-pt De Cuyper! "
                "Result? 44 total points, 8th place, beaten by SEVEN managers who didn't touch a single chip! 'Marve of the Match'? More like Tragedy of the Match!"
            ),
            'verdict': "Verdict: All-Time Free Hit Hall of Shame—Sold Haaland & Benched 14-Pt Ajer for 44 Pts",
        },
        {
            'name_match': 'Dennis',
            'rank': 9,
            'net_pts': 40,
            'badge': '🚨 9TH (SOLD 13P MGW ON -4 & 666 PTS!)',
            'title': "Torque Dennis - 'DenniSkills' Sells 13-Pt Gibbs-White on -4 Hit, Benches 10p Hall & Hits 666 Pts!",
            'body': (
                "The recovery engine at 'DenniSkills' is still misfiring on three cylinders—though technically climbing 1 spot from 10th to 9th only because Samuel drove off a cliff! "
                "After hitting rock bottom on 24 points in GW 11, Dennis popped a -4 transfer hit and pulled off a masterpiece in reverse scouting: "
                "he SOLD Nottingham Forest's Morgan Gibbs-White—who immediately scored TWO GOALS for 13 POINTS against Chelsea—to bring in 7-point Florian Wirtz! "
                "Then Dennis owned 10-point Lewis Hall and parked him comfortably on the bench (12 bench points wasted), ignored 9-point Haaland, and gave the captain's armband to 2-point Nicolas Jackson (4p total)! "
                "Meanwhile, Dennis remains locked in the Defaulters Ward with Ksh. 1,500.00 overdue since GW 5—and sits on an ominously cursed total of 666 overall season points!"
            ),
            'verdict': "Verdict: Sold a 13-Pt Brace on a -4, Benched 10-Pt Hall & Haunted by 666 Season Pts",
        },
        {
            'name_match': 'Samuel',
            'rank': 10,
            'net_pts': 26,
            'badge': '🤡 10TH DEAD LAST (-12 HIT TO 26 PTS!)',
            'title': "Samuel Wambua - 'maggry shiners' Detonates Season-Record -12 Hit & Crashes 7 Spots to 10th!",
            'body': (
                "TAKE A BOW, WOODEN SPOON KING OF DECEMBER! Seven days after clearing his debt and shining into 3rd place cash, Samuel Wambua took steel wool to his 'maggry shiners' and shredded them into dust with a SEASON-RECORD MINUS TWELVE (-12) POINT HIT! "
                "Look closely at his four GW 12 transfers—each worse than the last: "
                "1) SOLD Erling Haaland (9p) to buy Nicolas Jackson (2p)... and CAPTAINED Jackson for 4 points! "
                "2) SOLD Kevin Schade (6p) to buy Florian Wirtz (7p)... then put Wirtz on the BENCH! "
                "3) SOLD Forster (0p) to buy Leeds's clean-sheet keeper James Trafford (7p)... and put Trafford on the BENCH too, starting 1-pt Tzolakis! "
                "4) SOLD Kostoulas (0p) for Isak (2p)! "
                "Samuel literally paid -12 transfer points to buy 14 bench points (Wirtz 7p + Trafford 7p inside a 19-point bench!), saw Calafiori hit 0p and Mbeumo hit 1p, turning 38 gross into 26 NET POINTS and crashing 7 places straight into dead last!"
            ),
            'verdict': "Verdict: Undisputed Clown of the Week—World-Record -12 Self-Sabotage to 10th Place",
        },
    ]

    for idx, rdata in enumerate(roasts_data):
        assert len(rdata['badge']) <= 50, f"Badge too long ({len(rdata['badge'])}): {rdata['badge']}"
        assert len(rdata['roast_title'] if 'roast_title' in rdata else rdata['title']) <= 255
        assert len(rdata['verdict']) <= 200
        member = Member.objects.filter(manager_name__icontains=rdata['name_match']).first()
        if not member:
            continue

        ManagerRoastItem.objects.create(
            edition=edition,
            member=member,
            rank_in_gw=rdata['rank'],
            net_points=rdata['net_pts'],
            badge=rdata['badge'],
            roast_title=rdata['title'],
            roast_body=rdata['body'],
            verdict=rdata['verdict'],
            order=idx + 1,
        )

    export_edition_to_disk(edition)
    print(f"[SUCCESS] Gazette Issue #{edition.edition_number} for GW {gw.number} published and exported to news/editions/gw12.json!")


if __name__ == '__main__':
    publish_gw12()
