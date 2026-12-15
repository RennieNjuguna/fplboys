import os
import sys
import django
from decimal import Decimal
from django.utils import timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fpl_boys.settings')
django.setup()

from league.models import Gameweek, Member, GameweekResult
from news.models import RoastEdition, ManagerRoastItem
from news.services.roast_engine import ensure_news_tables_exist
from news.services.gazette_storage import export_edition_to_disk


def publish_gw15():
    ensure_news_tables_exist()
    gw = Gameweek.objects.get(number=15)

    # Sync GW15 GameweekResult payouts with verified production leaderboard screenshot:
    # Pos 1: Benn Mwangi (75 net) -> Ineligible
    # Pos 2: Aron Mangati (72 net) -> Ksh. 250.00
    # Pos 3: Marve Mathingu (70 net) -> Ksh. 166.67 (Ksh. 167 displayed)
    # Pos 4: Samuel Wambua (67 net, 71 gross -4) -> Ksh. 83.33 (Ksh. 83 displayed)
    payout_map = {
        'Aron': Decimal('250.00'),
        'Marve': Decimal('166.67'),
        'Samuel': Decimal('83.33'),
    }

    for res in GameweekResult.objects.filter(gameweek=gw).select_related('member'):
        m_name = res.member.manager_name
        prize = Decimal('0.00')
        is_top3 = False
        for key, amount in payout_map.items():
            if key in m_name:
                prize = amount
                is_top3 = True
                break
        res.gw_prize_won = prize
        res.is_top3 = is_top3
        res.save(update_fields=['gw_prize_won', 'is_top3'])

    gw.payout_calculated = True
    gw.save(update_fields=['payout_calculated'])

    headline = (
        "REBOOTED & RUTHLESS: TOKEN-BROKE GAZETTE RETURNS AS BRIGHT DUMPS 20-PT JACKSON TO FINISH LAST, "
        "BENN BURNS KSH. 250 AGAIN, & ARON CONQUERS BACK-TO-BACK!"
    )
    subheadline = (
        "Issue #15 Mid-December AI Bailout Special (Covering GW 13-15 Blackout): Arons pockets Ksh. 500 in two weeks; "
        "Dennis won GW13 & GW14 in debt for zero coins; Benn forfeits 1st again; Phill Me In FC crashes to 10th on 34 pts."
    )

    chief_editor = "The Token-Restored League Scribe"
    weather_report = (
        "AI server racks restarted after two weeks of unpaid GPU bills; 20-pt Nicolas Jackson meteor shower "
        "obliterating Bright in 10th place while raining cash on Arons."
    )

    editorial_lead = (
        "WE ARE BACK ON AIR! First, an urgent public apology from the Editorial Finance Desk: following our December kickoff broadsheet, "
        "the Gazette's printing-press supercomputer ran completely out of AI tokens during Gameweeks 13 and 14—forced to beg King Chris and Torque Dennis "
        "for emergency server credit (which obviously bounced harder than an unpaid cheque)! "
        "With no digital sheriff patrolling the league for two unmonitored weeks, absolute mid-December anarchy erupted in the dark! "
        "During the GW 13–14 AI Blackout, Torque Dennis ('DenniSkills') shamelessly conquered 1st place BACK-TO-BACK—69 points in GW 13 and 56 points in GW 14—only to forfeit KSH. 500.00 across both Sundays straight into the pockets of Renny Muragu (GW 13 Ksh. 250) and 3rd-place Aron Mangati (GW 14 Ksh. 250)! "
        "In GW 14, Erick Muchira's Swahili river crocodile ('mambaaa') even surged to 2nd on 54 points before throwing his silver straight down the drainage ditch of ineligibility! "
        "Now our compute bill is paid, the press is humming in GW 15, and boy did we miss some comedy! "
        "At the summit of GW 15, Benn Mwangi ('Odysseus Reign') pulled the exact same self-immolation he staged in GW 12: he soared +5 spots to 1st place on 75 points—keeping Nicolas Jackson's 20-point Villa rampage—AND GOT FLAGGED INELIGIBLE AGAIN, handing ANOTHER Ksh. 250.00 jackpot to Aron Mangati ('Arons') on 72 points! "
        "Yes, read that twice: Aron Mangati has won BACK-TO-BACK KSH. 250 JACKPOTS (Ksh. 500 in 14 days!) courtesy of defaulting 1st-place kings! "
        "Marve Mathingu ('Marve of the Match') spiked +40 points from GW 14 to bank Ksh. 167 despite wasting 25 bench points (Ødegaard 15p, Rogers 10p), while debt-reformed Samuel Wambua ('maggry shiners fc') settled his blacklist arrears and took a -4 hit to steal Ksh. 83 in 4th! "
        "And down in the GW 15 basement? Mini-league leader Bright Ottore ('Phill Me In FC') sold Nicolas Jackson (20p) and Manzambi (11p) before Villa's 6-0 demolition of Coventry, captained 2-pt Igor Thiago, benched 10-pt Pascal Groß, and crashed to his first 10th-place Wooden Spoon of the season on 34 points!"
    )

    aron = Member.objects.filter(manager_name__icontains="Aron").first()
    bright = Member.objects.filter(manager_name__icontains="Bright").first()

    king = aron
    king_reason = (
        "KING OF THE HEIST & BACK-TO-BACK JACKPOTS! During the AI token blackout in GW 14, Aron finished 3rd on 50 points and vaulted two ineligible defaulters (Dennis & Erick) for Ksh. 250.00. "
        "In GW 15, 'Arons' rode 20-pt Nicolas Jackson, 10-pt Morgan Rogers, 9-pt Semi Ajayi, and 12-pt captain Haaland to 72 points—watching Benn Mwangi self-destruct in 1st so Aron could pocket ANOTHER Ksh. 250.00 jackpot (Ksh. 500 across 2 weeks)!"
    )

    clown = bright
    clown_reason = (
        "HISTORIC 10TH-PLACE IMPLOSION BY THE LEAGUE LEADER! After six straight weeks of printing cash (GW 9–14), World #240k genius Bright Ottore panicked before GW 15: "
        "he SOLD Aston Villa's Nicolas Jackson (20 pts: hat-trick + assist in 6-0 vs Coventry!) and Manzambi (11 pts!), brought in and CAPTAINED Brentford's Igor Thiago (2 x 2 = 4 pts), "
        "and left 10-pt Pascal Groß on his bench! Scoring just 34 points, 'Phill Me In FC' dropped 6 places to DEAD LAST (10th) and plummeted to #698,501 in the world!"
    )

    quote_of_the_week = (
        "\"The Gazette ran out of AI tokens for two weeks, so I won GW 13 and GW 14 back-to-back with zero witnesses and zero shillings—and Bright still sold Jackson for 20 points!\" — Torque Dennis"
    )
    quote_author = "Torque Dennis (DenniSkills & Two-Time Unpaid Blackout Phantom)"

    defaulter_roast = (
        "🚨 TREASURY WALL OF SHAME (GW 13–15 BLACKOUT + GW 15 VERDICT): Our servers ran out of AI tokens because nobody could borrow Ksh. 500 from these four chronic defaulters! "
        "1. Benn Mwangi ('Odysseus Reign'): THE DECEMBER REPEAT OFFENDER! After throwing away Ksh. 250 in 1st place in GW 12, Odysseus paid up for GW 13–14, then slipped back into INELIGIBLE status the exact second he hit 75 points in GW 15—gifting Aron Ksh. 250! Two #1 finishes in four weeks, Ksh. 500 vaporized! "
        "2. Torque Dennis ('DenniSkills'): THE BLACKOUT PHANTOM! Won 1st on pitch in BOTH GW 13 (69p) AND GW 14 (56p) while ineligible, tossing Ksh. 500 straight to Renny and Aron—plus remains flagged in GW 15 (Ksh. 1,000.00 forfeited across five podiums)! "
        "3. Erick Muchira ('mambaaa'): NINE CONSECUTIVE WEEKS UNPAID (GW 7–15)! Surged to 2nd in GW 14 (54p) only to forfeit Ksh. 250 from the muddy Athi riverbank with Ksh. 0.00 won all season! "
        "4. King Chris ('The_Painter..'): 13-PEAT OF LATE FINES & ALL 15 GAMEWEEKS IN DEFAULT! While the Gazette AI begged for coins, Chris's unpaid tab learned to walk and write its own Christmas wishlist! Meanwhile, credit to Samuel Wambua ('maggry shiners fc'): ineligible in GW 13–14, cleared his fines before GW 15, and immediately cashed Ksh. 83!"
    )

    transfer_hit_roast = (
        "💥 THE 20-PT NICOLAS JACKSON MASSACRE & BENCH CEMETERY: "
        "Three straight GWs of madness: Samuel Wambua fired a Bench Boost + -8 hit in GW 13 (re-buying 8-pt Haaland one week after selling him on a -12 hit!), stayed in hit-addiction rehab in GW 14, and still burned -4 in GW 15 (selling 10-pt Rogers for 3-pt Bruno!) to sit at -24 pts in hits across four weeks! "
        "Before GW 15, Aston Villa obliterated Coventry 6-0 with Nicolas Jackson exploding for 20 POINTS (3G, 1A, CS, 3B) right after THREE MANAGERS dumped him: "
        "Bright Ottore sold Jackson (20p) + Manzambi (11p) for Thiago (4p C) + Lewis-Potter (9p) and finished dead last; Marvin Owino sold Jackson (20p) for Calvert-Lewin (2p) and benched him; Erick Muchira sold Jackson (20p) for Mateta (13p) while also buying non-playing Cunha (0p)! "
        "And look at the GW 15 bench waste: Marve wasted 25 pts (Ødegaard 15p brace, Rogers 10p); Dennis wasted 21 pts (Giles 10p, Muharemović 8p) and sold 10-pt Rogers for 2-pt Gibbs-White; Samuel benched 11-pt Trafford (though started 10-pt Tzolakis); Benn benched 10-pt Rogers; Chris & Renny captained 2-pt Isak for a 3rd straight week (after Benn finally ended his 7-week streak of benching Calvert-Lewin—only for DCL to score 2 pts the moment he started!)."
    )

    classifieds = [
        {
            'title': "GOFUNDME SUCCESS: AI Gazette Token Bailout Drive",
            'desc': "Emergency server tokens secured! Unlike King Chris (15 weeks unpaid) and Erick Muchira (9 weeks unpaid), our GPU cluster has finally cleared its M-Pesa arrears to resume roasting your red arrows.",
            'contact': "Editorial Token Treasury Desk"
        },
        {
            'title': "TRAGEDY SALE: Bright's Unused Nicolas Jackson & Manzambi Points",
            'desc': "31 Aston Villa points (Jackson 20p, Manzambi 11p) recklessly sold before a 6-0 win over Coventry, swapped for Igor Thiago (4p C). Comes with 10-pt Pascal Groß frozen on the bench and a #698k global rank crash.",
            'contact': "Phill Me In Crisis Hotline"
        },
        {
            'title': "LOST & FOUND: Benn Mwangi's Second December Ksh. 250 Cheque",
            'desc': "Last seen sitting on top of 75 points in GW 15 before vanishing into Aron Mangati's bank account. Matches the first Ksh. 250 cheque Benn left behind in GW 12.",
            'contact': "Odysseus Pawn & Fine Office"
        },
        {
            'title': "RECRUITING: Full-Time Trophy Courier for DenniSkills",
            'desc': "Wanted to carry 1st-place trophies from GW 10, GW 13, and GW 14 straight over to Marvin, Renny, and Aron while Dennis stares at his Ineligible badge from #3 overall.",
            'contact': "Call 0800-ZERO-SHILLINGS"
        }
    ]

    edition, _ = RoastEdition.objects.update_or_create(
        gameweek=gw,
        defaults={
            'edition_number': 15,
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
            'net_pts': 75,
            'badge': '🚨 1ST ON 75 PTS (BURNED ANOTHER KSH. 250!)',
            'title': "Benn Mwangi - 'Odysseus Reign' Hits 75 Pts in 1st & Forfeits Another Ksh. 250 Jackpot!",
            'body': (
                "STOP ME IF YOU HAVE HEARD THIS GREEK MYTH BEFORE! In GW 12, Benn Mwangi topped the league on 58 points and threw Ksh. 250 into Marvin's offering plate because he was ineligible. "
                "During our AI token blackout, Benn sensibly stayed paid for GW 13 (47p) and GW 14 (40p—though benching 20 pts including DCL's 13-pt brace in his 7th straight week of DCL bench torture!). "
                "Then in GW 15, Benn finally started Calvert-Lewin (2p), rode Nicolas Jackson's 20-pt Villa explosion, Manzambi (11p), Groß (10p), Hall (9p), and Haaland (12p C) to surge +5 spots to 75 POINTS AND OUTRIGHT 1ST PLACE... "
                "ONLY TO BE FLAGGED INELIGIBLE AGAIN AND HAND KSH. 250.00 STRAIGHT TO ARON! Odysseus can conquer Troy twice in December, yet somehow keeps dropping his wallet at the finish line!"
            ),
            'verdict': "Verdict: Two December #1 Finishes, Two Forfeited Jackpots (-Ksh. 500 Self-Inflicted)",
        },
        {
            'name_match': 'Aron',
            'rank': 2,
            'net_pts': 72,
            'badge': '👑 2ND ON PITCH / WON KSH. 250 (2 IN A ROW!)',
            'title': "Aron Mangati - 'Arons' Rides 20-Pt Jackson & Benn's Default to Back-to-Back Ksh. 250 Jackpots!",
            'body': (
                "HIDE YOUR WALLETS FROM ARON MANGATI! The quiet assassin at 'Arons' has turned into the league's most ruthless payday sniper while the Gazette's AI was offline! "
                "In GW 14, Aron finished 3rd on 50 points and stepped right over two ineligible defaulters (Dennis & Erick) to snatch Ksh. 250. "
                "In GW 15, Aron repeated the heist with style: keeping faith in Nicolas Jackson (20p), Morgan Rogers (10p), Semi Ajayi (9p), Cole Palmer (7p), Alisson (6p), and captain Haaland (12p) to post 72 net points—overcoming Ipswich defender Diop's -1! "
                "Thanks to Benn Mwangi defaulting at #1, Aron bags HIS SECOND CONSECUTIVE KSH. 250 JACKPOT (Ksh. 541.67 across his last four weeks, jumping to Ksh. 833.34 season earnings)!"
            ),
            'verdict': "Verdict: Undisputed Cash King—Back-to-Back Ksh. 250 Jackpots in GW 14 & GW 15!",
        },
        {
            'name_match': 'Marve',
            'rank': 3,
            'net_pts': 70,
            'badge': '🥈 3RD PLACE (WON KSH. 167 DESPITE 25P BENCH!)',
            'title': "Marve Mathingu - 'Marve of the Match' Jumps +6 on 70 Pts to Bank Ksh. 167 Despite 25 Bench Pts!",
            'body': (
                "WHAT A DECEMBER ROLLERCOASTER! Marve took Ksh. 83 in GW 13 (48p), crashed 5 spots to tied-last in GW 14 (30p), and erupted +40 points up the table in GW 15 to 3rd on pitch and Ksh. 166.67 (Ksh. 167 displayed)! "
                "He nailed a Mitchell -> Lewis Hall (9p) swap alongside Nicolas Jackson (20p), Groß (10p), Kerkez (7p), and Calafiori (5p) to hit 70 gross points—which is insane when you realize he captained Harvey Barnes for just 6 points AND left TWENTY-FIVE POINTS rotting on his bench (Arsenal brace hero Ødegaard 15p AND Chelsea's Rogers 10p)! "
                "Imagine how dangerous 'Marve of the Match' would be if he actually started his best midfielders!"
            ),
            'verdict': "Verdict: +6 Surge to Podium Silver Loot Despite Leaving 25 Pts on the Bench (Ksh. 167)",
        },
        {
            'name_match': 'Samuel',
            'rank': 4,
            'net_pts': 67,
            'badge': '🥉 4TH PLACE (PAID DEBT & CASHED KSH. 83!)',
            'title': "Samuel Wambua - 'maggry shiners' Clears Arrears, Survives Another Hit (-4) & Bags Ksh. 83!",
            'body': (
                "THE PRODIGAL SHINER HAS PAID HIS TITHES! After GW 12's -12 catastrophe, Samuel went rogue during the AI token drought: burning his Bench Boost AND ANOTHER -8 hit in GW 13 (paying -8 to re-buy Haaland right after paying -12 to sell him!) while flagged ineligible in GW 13 & GW 14! "
                "Before GW 15, Samuel finally dusted off M-Pesa, cleared his arrears, and climbed +3 spots to 4th (67 net = 71 gross - 4 hit)! "
                "Sure, he still couldn't resist a -4 hit (selling 10-pt Rogers for 3-pt Bruno!) and benched 11-pt Trafford behind 10-pt Tzolakis, but keeping Nicolas Jackson (20p), Haaland (12p C), and Groß (10p) saw 'maggry shiners fc' jump Benn for Ksh. 83.33 (passing Ksh. 1,125 total winnings)!"
            ),
            'verdict': "Verdict: Blacklist Cleared & Bronze Cash Collected, Hit Addiction Now -24 Over 4 GWs (Ksh. 83)",
        },
        {
            'name_match': 'Erick',
            'rank': 5,
            'net_pts': 66,
            'badge': '🐊 5TH (SELLS 20P JACKSON & 9TH WEEK IN DEBT)',
            'title': "Erick Muchira - 'mambaaa' Crocodile Chases Cash Away With 9-Week Debt & Jackson Sale!",
            'body': (
                "TEARS IN THE ATHI RIVER REEDS! For the record, 'mambaaa' is the mighty Swahili crocodile—and in GW 14 during our token drought, the great predator finally surfaced to 2nd place on 54 points (26-pt captain DCL!), ONLY TO WATCH KSH. 250 SWIM STRAIGHT TO ARON BECAUSE HE WAS INELIGIBLE! "
                "Worse, right before GW 15, the crocodile bit its own foot off by SELLING Nicolas Jackson (20p) for Mateta (13p) and buying Matheus Cunha (0 mins) for Cherki (1p)! "
                "Haaland (12p C), Groß (10p), Ajayi (9p), and Bogle (6p) salvaged 66 points (5th place), leaving Erick ineligible for his NINTH CONSECUTIVE WEEK (GW 7–15) with Ksh. 0.00 in cash winnings all season!"
            ),
            'verdict': "Verdict: 9th Week in the Mudbank, Sold 20-Pt Jackson & Still Zero Shillings Won",
        },
        {
            'name_match': 'Chris',
            'rank': 6,
            'net_pts': 64,
            'badge': '🤡 6TH ON PTS (13-PEAT FINES & ISAK CAPTAIN!)',
            'title': "King Chris - 'The_Painter..' Hits 13-Peat of Late Fines & Caps 2-Pt Isak Three Weeks Straight!",
            'body': (
                "THE ETERNAL MONUMENT TO UNPAID INVOICES RETURNS! King Chris actually scraped a respectable 64 points in GW 15—carried by Manzambi (11p), Rogers (10p), Hall (9p), Egan (7p), Mbeumo (6p), and Calafiori (5p), even with 8-pt Kostoulas sitting on his bench! "
                "Why wasn't he fighting for 1st? Because after anchoring dead-last 36p (GW 13) and 35p (GW 14), Chris just CAPTAINED 2-POINT ALEXANDER ISAK FOR THE THIRD STRAIGHT GAMEWEEK (GW 13: 4p, GW 14: 4p, GW 15: 4p) while Haaland sat right there in his XI! "
                "Financially, The_Painter.. hits GW 15 INELIGIBLE for all 15 weeks (a 13-peat of late fines since GW 3) and zero shillings won—his unpaid paint fumes nearly choked our AI server!"
            ),
            'verdict': "Verdict: 15 Weeks Unpaid, 13-Peat of Late Fines & Triple-Blinded by Isak Captaincy",
        },
        {
            'name_match': 'Dennis',
            'rank': 7,
            'net_pts': 56,
            'badge': '🚨 7TH (FORFEITED GW13+14 CASH & 21P BENCH!)',
            'title': "Torque Dennis - 'DenniSkills' Gives Away Ksh. 500 During Blackout, Then Drops to 7th With 21p Bench!",
            'body': (
                "SOMEONE GIVE DENNIS AN OSCAR FOR CHARITABLE SELF-SABOTAGE! While our printing press was out of AI tokens in GW 13 and GW 14, Torque Dennis casually finished 1ST PLACE BACK-TO-BACK—scoring 69 pts in GW 13 (Barnes 15p!) and 56 pts in GW 14 (26-pt captain DCL!)—AND COLLECTED EXACTLY ZERO SHILLINGS BECAUSE HE REFUSES TO CLEAR HIS ARREARS! "
                "That makes FIVE forfeited podium prizes across GW 7–14 totaling Ksh. 1,000.00 handed away! "
                "Then in GW 15, karma tapped Dennis on the shoulder: he sold 10-pt Morgan Rogers for 2-pt Gibbs-White, stranded 21 POINTS on his bench (Giles 10p, Muharemović 8p, Evanilson 2p, Petrović 1p), and plunged 6 spots from 1st to 7th on 56 points—still ineligible and sitting 3rd overall on 847 unpaid points!"
            ),
            'verdict': "Verdict: #3 Overall Playing for Charity—Zero Skills on M-Pesa, 21 Bench Pts Wasted",
        },
        {
            'name_match': 'Marvin',
            'rank': 8,
            'net_pts': 51,
            'badge': '📉 8TH PLACE (DROPPED "CHURCH" & 20P JACKSON!)',
            'title': "Marvin Owino - 'Don Bosco' Rebrands, Sells 20-Pt Jackson & Drops to 8th on 51 Pts!",
            'body': (
                "DID THE TITHE WELL FINALLY RUN DRY?! Notice that Marvin shortened 'Church of Don Bosco' to simply 'Don Bosco'—perhaps out of respect after selling his best miracle! "
                "During our blackout, Don Bosco suffered a 41-pt slump in GW 13 before sneaking a Ksh. 83 inheritance from 5th place in GW 14 (42p). "
                "Then right before GW 15, Marvin unloaded Aston Villa's Nicolas Jackson (20 PTS!!) to bring in Dominic Calvert-Lewin (2 pts!)—AND BENCHED DCL alongside 9-pt Semi Ajayi (12 bench pts)! "
                "Even with Haaland (12p C) and Groß (10p), 51 points sent Marvin spiraling 3 places to 8th—watching Aron snatch the defaulter jackpot trade Don Bosco used to monopolize!"
            ),
            'verdict': "Verdict: Sold 20-Pt Jackson for 2-Pt Benchwarmer DCL as Parish Luck Evaporates",
        },
        {
            'name_match': 'Renny',
            'rank': 9,
            'net_pts': 43,
            'badge': '📉 9TH PLACE (3RD STRAIGHT 4-PT ISAK CAPTAIN!)',
            'title': "Renny Muragu - 'The Young Ones' Caps 4-Pt Isak Three Weeks Running & Stays Trapped in 9th!",
            'body': (
                "SOMEONE CHECK THE NURSERY SCHOOL FOR CONCUSSION PROTOCOLS! Renny Muragu kicked off the blackout in glorious style—winning Ksh. 250 in GW 13 (58 pts, riding 15-pt Barnes & 10-pt Wirtz)! "
                "Wait—notice that even in GW 13 he captained 2-pt Alexander Isak (4 pts). In GW 14 he crashed 7 places to tied-last on 30 points... WHILE CAPTAINING ISAK (4 pts)! "
                "And in GW 15? He stubbornly left the armband on 2-pt Isak FOR THE THIRD STRAIGHT WEEK (12 total captain points across three consecutive gameweeks!) while leaving 10-pt Kostas Tzolakis benched behind 0-pt Spurs keeper Kinský (12 bench pts)! "
                "From Ksh. 250 champion in GW 13 to 9th-place bottom feeder in GW 14 & GW 15!"
            ),
            'verdict': "Verdict: Kindergarten Mutiny—Three Straight Weeks of 4-Pt Isak Captaincy Pain",
        },
        {
            'name_match': 'Bright',
            'rank': 10,
            'net_pts': 34,
            'badge': '🤡 10TH DEAD LAST (SOLD 31P VILLA FOR 4P CAP!)',
            'title': "Bright Ottore - 'Phill Me In FC' Sells Jackson (20p) & Manzambi (11p), Caps Thiago (4p) & Finishes LAST!",
            'body': (
                "THE MIGHTY HAVE FALLEN OFF THE EMPIRE STATE BUILDING! Six consecutive payouts (GW 9–14, adding Ksh. 333 more during the blackout to hit Ksh. 1,750 total!) convinced World #240,630 leader Bright Ottore he was invincible! "
                "Then right before the GW 15 deadline, Bright hit self-destruct with THREE catastrophic transfers: "
                "1) SOLD Aston Villa's Nicolas Jackson (who scored 20 POINTS: 3G, 1A, CS, 3B in Villa's 6-0 demolition of Coventry!) for Brentford's Igor Thiago (2 pts)—AND CAPTAINED THIAGO (4 pts)! "
                "2) SOLD Villa's Manzambi (11 PTS: 1G, 1A) for Lewis-Potter (9p)! "
                "3) SOLD M.Sangaré (5p) for Rudoni (2p), while parking 10-pt Pascal Groß cleanly on his bench! "
                "Result? 34 points, Bright's FIRST-EVER 10th-place Wooden Spoon of the season, and a 458,000-place global rank plunge to #698,501!"
            ),
            'verdict': "Verdict: Undisputed Clown of Issue #15—Dumped 36 Pts of Transfers to Crash to 10th!",
        },
    ]

    for idx, rdata in enumerate(roasts_data):
        assert len(rdata['badge']) <= 50, f"Badge too long ({len(rdata['badge'])}): {rdata['badge']}"
        assert len(rdata['title']) <= 255, f"Title too long ({len(rdata['title'])}): {rdata['title']}"
        assert len(rdata['verdict']) <= 200, f"Verdict too long ({len(rdata['verdict'])}): {rdata['verdict']}"
        member = Member.objects.filter(manager_name__icontains=rdata['name_match']).first()
        if not member:
            raise RuntimeError(f"Member not found for {rdata['name_match']}")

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
    print(f"[SUCCESS] Gazette Issue #{edition.edition_number} for GW {gw.number} published and exported to news/editions/gw15.json!")


if __name__ == '__main__':
    publish_gw15()
