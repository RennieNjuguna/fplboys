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


def publish_gw11():
    ensure_news_tables_exist()
    gw = Gameweek.objects.get(number=11)

    # 1. Update GameweekResult prize allocations:
    # 1st: Bright Ottore (55 net pts) = Ksh. 250.00
    # 2nd: Renny Muragu (51 net pts) = Ksh. 167.00
    # 3rd: Samuel Wambua (47 net pts) = Ksh. 83.00
    # Flagged / Ineligible: King Chris (34p), Erick Muchira (32p), Benn Mwangi (28p), Torque Dennis (24p)
    payout_map = {
        'Bright': Decimal('250.00'),
        'Renny': Decimal('167.00'),
        'Samuel': Decimal('83.00'),
    }

    for res in GameweekResult.objects.filter(gameweek=gw).select_related('member'):
        m_name = res.member.manager_name
        prize = Decimal('0.00')
        is_top3 = False
        for k, p in payout_map.items():
            if k in m_name:
                prize = p
                is_top3 = True
                break
        res.gw_prize_won = prize
        res.is_top3 = is_top3
        res.save(update_fields=['gw_prize_won', 'is_top3'])

    # 2. Build Broadsheet Content (Early Christmas Special & Savage Team Name Banter)
    headline = "EARLY XMAS CARNAGE: BRIGHT FILLS HIS STOCKING ON 55 PTS, DENNIS CRASHES 48 PTS TO DEAD LAST, & THE MAMBA SHEDS CROCODILE TEARS IN DEBT!"
    subheadline = "Issue #11 Early Christmas Special: Phill Me In FC banks Ksh. 250 gold, toddlers The Young Ones survive Tarkowski's -4 on Bench Boost, Samuel shines back onto the podium, Benn debuts in the defaulter ward, and Chris hits a 9-month debt gestation."
    
    chief_editor = "The League Scribe & Chief Banter Executioner"
    weather_report = "Freezing winter blizzard at Stamford Bridge, torrential crocodile tears along the mambaaa riverbank, and Santa stuffing coal into four defaulter stockings."

    editorial_lead = (
        "Ho, ho, holy disaster! Christmas is just around the corner, festive carols are in the air, and Santa Claus has already finalized his naughty and nice list for the FPL Boys League! "
        "While the righteous managers are filling their holiday stockings with crisp M-Pesa notes, our defaulters are receiving pure lumps of coal! "
        "Gameweek 11 was an icy winter slaughterhouse. At the pinnacle, Bright Ottore ('Phill Me In FC') proved you don't need a hundred points to feast: a modest 55 net points was enough to blow the frozen competition out of the water and bank the Ksh. 250.00 jackpot, taking his season loot to a kingly Ksh. 1,000! "
        "Right behind him, Renny Muragu's toddlers at 'The Young Ones' pulled off a comedy miracle: they burned their BENCH BOOST chip, took a -4 transfer hit, ate James Tarkowski's soul-crushing MINUS FOUR (-4) disasterclass, and STILL took 2nd place cash (Ksh. 167.00)! "
        "And in 3rd place, Samuel Wambua ('maggry shiners fc') cleared his debt, shined his boots, and walked straight back into the money for Ksh. 83.00! "
        "Meanwhile, the Defaulters Ward has reached fever pitch: Torque Dennis plummeted from 1st in GW 10 (72 pts) down to DEAD LAST in GW 11 with a horrifying TWENTY-FOUR (24) POINTS! "
        "Erick Muchira's 'mambaaa'—the Swahili river crocodile—was spotted shedding literal crocodile tears in tied-6th place with 32 points, completely toothless and locked in debt for the 5th week running! "
        "Benn Mwangi ('Odysseus Reign') finally got shipwrecked at 28 points and made his debut on the defaulters blacklist! "
        "And King Chris has reached the mythological NINE-PEAT OF SHAME: nine consecutive weeks without paying dues! That's a full human pregnancy, Chris! "
        "Merry early Christmas, gentlemen—the roast is served piping hot!"
    )

    bright = Member.objects.filter(manager_name__icontains="Bright").first()
    dennis = Member.objects.filter(manager_name__icontains="Dennis").first()

    king = bright
    king_reason = (
        "Bright Ottore ('Phill Me In FC') filled his Christmas stocking to the brim! In a frozen, low-scoring gameweek where everyone else choked on their holiday eggnog, Bright calmly navigated Liverpool's 4-0 demolition of United with 14-point Florian Wirtz and 8-point Marcus Tavernier to claim outright 1st place and his third weekly jackpot (Ksh. 250.00), crossing the Ksh. 1,000 season earnings milestone!"
    )

    clown = dennis
    clown_reason = (
        "THE COLLAPSE OF THE CENTURY! In GW 10, Dennis had 72 points and won the league (forfeited due to fines). In GW 11, 'DenniSkills' displayed ZERO skills: plunging an unbelievable FORTY-EIGHT POINTS down to dead last on 24 points! He started James Tarkowski (-4p), captained Haaland (4p), and was flagged as ineligible for the 5th week running. From the penthouse straight into the sewer pipe in 7 days!"
    )

    quote_of_the_week = "\"Nine weeks. I haven't paid my league dues in nine weeks. A whole human baby can be conceived and born in the time I've been on the defaulters list.\" — King Chris"
    quote_author = "King Chris (The_Painter.. & 9-Month Debt Gestation Record Holder)"

    defaulter_roast = (
        "🚨 TREASURY WALL OF SHAME (GW 11 — SANTA'S NAUGHTY LIST): Santa is bringing switches and coal to four repeat offenders! "
        "1. King Chris: THE NINE-PEAT OF SHAME! Nine straight gameweeks of dodging the treasurer. The interest on his debt is now funding the league's Christmas turkey! "
        "2. Erick Muchira ('mambaaa'): 5th week in default! The Swahili crocodile is basking on the mudbanks of 32 points, toothless, broke, and shedding crocodile tears as the cash slips away. "
        "3. Torque Dennis: 5th week in default! Plunged from 72 points to 24 points, completely unhinged and bankrupt. "
        "4. Benn Mwangi ('Odysseus Reign'): The Greek wanderer's lucky ship finally sank! After looting the treasury for three straight weeks, Benn forgot to pay his dues, scored 28 points, and was locked inside the defaulters cell! "
        "Clear your tabs before Christmas, gentlemen, or you will be barred from the holiday buffet!"
    )

    transfer_hit_roast = (
        "💥 THE TARKOWSKI -4 NIGHTMARE & THE CHRISTMAS LOW-SCORING FREEZER: Everton's 0-4 slaughter at Brentford unleashed the ultimate FPL gift of coal: James Tarkowski scored MINUS FOUR POINTS (-4)! "
        "Four managers willingly put Tarkowski in their starting XI and ate the -4: Renny (-4p), Erick (-4p), Aron (-4p), and Dennis (-4p)! "
        "Meanwhile, Erling Haaland blanked AGAIN (2 pts -> 4 pts as captain in City's 1-1 home draw with Fulham), and nine out of ten managers captained him! "
        "Only Renny Muragu had the festive wisdom to captain Alexander Isak for 10 points! "
        "And on the benches, Benn Mwangi committed his FOURTH CONSECUTIVE FELONY by benching 9-point Dominic Calvert-Lewin (Leeds battered Chelsea 4-1 at the Bridge), while Aron Mangati also benched Calvert-Lewin!"
    )

    classifieds = [
        {
            'title': "WANTED: Dentist for Erick's Crocodile (mambaaa)",
            'desc': "The mambaaa river reptile has lost all its teeth after scoring 32 points and eating Tarkowski's -4. Urgently seeking dental work and M-Pesa rehabilitation before Christmas.",
            'contact': "River Tana Crocodile Sanctuary"
        },
        {
            'title': "CRASH INVESTIGATION: Dennis's 48-Point Plunge",
            'desc': "Federal aviation authorities investigating the catastrophic crash of DenniSkills from 72 points (1st place) down to 24 points (10th place). Black box recovered at Goodison Park.",
            'contact': "Call 0800-DENNI-SKILLS-LOST"
        },
        {
            'title': "OBSTETRICS NOTICE: Chris's 9-Month Debt Baby",
            'desc': "Congratulations to King Chris! His unpaid dues have now reached full 9-month term. Baby 'Nyama Choma' is due any day now. Diaper donations accepted.",
            'contact': "The Maternity Defaulter Ward"
        },
        {
            'title': "RESELLER: Benn Mwangi's Benched Calvert-Lewin Hauls",
            'desc': "Benn has now benched Dominic Calvert-Lewin for 9 points across multiple weeks while scoring 28 points himself. Inquire at Odysseus Shipwreck Salvage.",
            'contact': "Odysseus Pawn & Bench Shop"
        }
    ]

    edition, created = RoastEdition.objects.update_or_create(
        gameweek=gw,
        defaults={
            'edition_number': 11,
            'headline': headline,
            'subheadline': subheadline,
            'publish_date': timezone.now(),
            'chief_editor': chief_editor,
            'weather_report': weather_report,
            'editorial_lead': editorial_lead,
            'clown_of_the_week': clown,
            'clown_reason': clown_reason,
            'king_of_the_week': king,
            'king_reason': king_reason,
            'quote_of_the_week': quote_of_the_week,
            'quote_author': quote_author,
            'defaulter_roast': defaulter_roast,
            'transfer_hit_roast': transfer_hit_roast,
            'classified_ads': classifieds,
            'is_published': True,
        }
    )

    edition.manager_roasts.all().delete()

    roasts_data = [
        # Rank 1: Bright Ottore
        {
            'name_match': 'Bright',
            'rank': 1,
            'net_pts': 55,
            'badge': '👑 1ST PLACE (STOCKING FULL OF KSH. 250 CASH)',
            'title': "Bright Ottore - 'Phill Me In' Fills His Christmas Stocking with Ksh. 250 Jackpot!",
            'body': "Ho ho ho! Bright Ottore is playing Santa Claus to himself while the rest of the league starves in the cold! In an icy, low-scoring gameweek where the league average dropped below freezing, Bright put together a professional 55 net points: Florian Wirtz (14 pts in Liverpool's 4-0 demolition of United), Marcus Tavernier (8 pts), Bernardo Silva (8 pts), Jan Paul van Hecke (6 pts), and Evanilson (6 pts). Bright scoops up another Ksh. 250.00 first-place prize—marking his THIRD weekly victory in five weeks, and pushing his season haul to a magnificent KSH. 1,000.00! Phill Me In FC is officially stuffed with holiday cheer!",
            'verdict': "Verdict: Outright Champion, King of the Winter, and KSH 1,000 Club Member (Ksh. 250.00)",
        },
        # Rank 2: Renny Muragu
        {
            'name_match': 'Renny',
            'rank': 2,
            'net_pts': 51,
            'badge': '🥈 2ND PLACE (TODDLER BENCH BOOST COMEDY & KSH. 167)',
            'title': "Renny Muragu - 'The Young Ones' Survives Tarkowski -4 on Bench Boost to Snatch Silver!",
            'body': "An absolute slapstick holiday cartoon! Renny Muragu's kindergarten squad at 'The Young Ones' activated their BENCH BOOST chip and took a -4 transfer hit. On the pitch, James Tarkowski scored MINUS FOUR POINTS (-4) in Everton's 0-4 humiliation at Brentford! But Renny pulled off the only galaxy-brain captaincy in the league: he dumped Haaland and CAPTAINED ALEXANDER ISAK FOR 10 POINTS (5 x 2)! Backed by Kostas Tzolakis (10 pts in Hull's clean sheet), Marcus Tavernier (8p), Kinsky (7p), and Barnes (7p), Renny climbed all the way to 51 net points and took 2nd place cash (Ksh. 167.00)! Toddlers running wild in the snow!",
            'verdict': "Verdict: Isak Captaincy Masterstroke Overcomes Tarkowski -4 Nightmare (Ksh. 167.00)",
        },
        # Rank 3: Samuel Wambua
        {
            'name_match': 'Samuel',
            'rank': 3,
            'net_pts': 47,
            'badge': '🥉 3RD PLACE (THE SHINERS POLISH OFF THEIR DEBT & CASH IN)',
            'title': "Samuel Wambua - 'maggry shiners' Clears the Blacklist & Shines Back Onto the Podium!",
            'body': "A festive resurrection for the shiners! After his humiliating Free Hit disaster in GW 10 landed him in the defaulters ward, Samuel did the honorable thing: he cleared his debts, paid his fines, and buffed his squad back to a shiny finish! With Kostas Tzolakis (10 pts), Marcus Tavernier (8 pts), Van Hecke (6 pts), Evanilson (6 pts), and Morgan Rogers (5 pts), Samuel scored 47 net points to take 3rd place cash (Ksh. 83.00)! That makes it FIVE podium finishes on the season for maggry shiners, taking his total prize money to Ksh. 874.66. Clean boots, clean ledger, and Christmas cash in hand!",
            'verdict': "Verdict: Debt Paid, Boots Shined, Bronze Cash Secured (Ksh. 83.00)",
        },
        # Rank 4: Marvin Owino
        {
            'name_match': 'Marvin',
            'rank': 4,
            'net_pts': 39,
            'badge': '📉 4TH PLACE (COLLECTION PLATE RUNS DRY AT 39 POINTS)',
            'title': "Marvin Owino - Church of Don Bosco Slumps to 39 Pts as Congregation Goes Quiet",
            'body': "No divine intervention this Sunday at the altar of Don Bosco! Fresh off scooping Dennis's forfeited jackpot to hit Ksh. 916 in season winnings, Father Marvin found himself in the confession booth. Beyond Marcus Tavernier (8p) and Alisson Becker (7p), the Don Bosco flock went completely astray: De Cuyper (1p), Calafiori (1p), Luka Vuskovic (0p in Brighton's 0-2 loss to Hull), and captain Haaland (4p) dragged him down to 39 points in 4th place. No Christmas bonus this week for the church, but with nearly a thousand shillings in the parish vault, the priests won't starve!",
            'verdict': "Verdict: The Collection Plate Stalled in 4th Place, Congregation Prays for GW 12",
        },
        # Rank 5 on Pitch (Ineligible): King Chris
        {
            'name_match': 'Chris',
            'rank': 5,
            'net_pts': 34,
            'badge': '🤡 5TH ON PTS (THE 9-MONTH DEBT GESTATION & 9-PEAT DEFAULTER)',
            'title': "King Chris - The Painter Delivers the 9-Month Debt Baby with a 9-Peat Default!",
            'body': "STAND AND DELIVER FOR THE PATRON OF CHRONIC INSOLVENCY! King Chris has achieved a medical miracle: NINE CONSECUTIVE WEEKS WITHOUT PAYING LEAGUE DUES! That is a full 9-month human gestation period—Chris could have conceived, carried, and delivered a healthy baby in the time he has spent running from the treasurer! On the pitch, Chris managed 34 points with Tavernier (8p) and Isak (5p), while benching Belloumi's 7 points. Even though he finished 5th, Chris remains strictly quarantined in the Defaulter Ward. Santa is bringing Chris a customized M-Pesa paybill in his stocking!",
            'verdict': "Verdict: Full-Term 9-Month Debt Gestation, The Ultimate Legend of Unpaid Fines",
        },
        # Tied Rank 6 on Pitch (Ineligible): Erick Muchira
        {
            'name_match': 'Erick',
            'rank': 6,
            'net_pts': 32,
            'badge': '🐊 TIED 6TH ON PTS (THE SWAHILI CROCODILE SHEDS CROCODILE TEARS)',
            'title': "Erick Muchira - 'mambaaa' Toothless Crocodile Lurks at 32 Pts & Cries in Default!",
            'body': "Beware the mambaaa—the mighty Swahili river crocodile! Except this crocodile has lost all its teeth and got washed up on a muddy sandbank! Erick’s crocodile squad started James Tarkowski for MINUS FOUR POINTS (-4), watched Calafiori (1p) and Mbeumo (1p) drown, and benched 11 points (including Semi Ajayi's 6 points and Enzo Le Fée's 3 points)! That left the mambaaa stranded on 32 net points in tied-6th place. And to complete the holiday tragedy: ERICK IS FLAGGED FOR THE 5TH CONSECUTIVE WEEK! A toothless reptile shedding literal crocodile tears while funding the league's goat banquet!",
            'verdict': "Verdict: Swahili Crocodile Drowns in the Shallows, Crying 5-Week Defaulter Tears",
        },
        # Tied Rank 6 on Pitch: Marve Mathingu
        {
            'name_match': 'Marve',
            'rank': 6,
            'net_pts': 32,
            'badge': '💀 TIED 6TH PLACE (FROM ODEGAARD PROPHET BACK TO -4 BASEMENT)',
            'title': "Marve Mathingu - 'Marve of the Match' Burns -4 Hit & Crashes Back to Reality at 32 Pts!",
            'body': "From hero to zero in seven days! In GW 10, Marve was the genius prophet who captained 22-point Odegaard and won Ksh. 167 silver. In GW 11, Marve celebrated by immediately burning another -4 transfer hit, benching his brain, and crashing back down to 32 net points! Calafiori (1p), De Cuyper (1p), Rayan Cherki (1p), and captain Haaland (4p) failed completely. Marve shares 6th place and will spend the upcoming holiday season remembering that one lucky captaincy doesn't cure a chronic transfer hit addiction!",
            'verdict': "Verdict: One-Week Wonder Snuffed Out by -4 Penalty and Midfield Ice Age",
        },
        # Rank 8 on Pitch (Ineligible): Benn Mwangi
        {
            'name_match': 'Benn',
            'rank': 8,
            'net_pts': 28,
            'badge': '🚨 8TH ON PTS (ODYSSEUS SHIPWRECKED AT 28 PTS & BLACKLISTED!)',
            'title': "Benn Mwangi - 'Odysseus Reign' Shipwrecked at 28 Pts, Benches DCL (9p), & Debuts in Debt!",
            'body': "THE TROJAN SHIP HAS HIT THE ROCKS! After looting the treasury for three consecutive weeks (Ksh. 417 banked), the mythical voyager Odysseus got caught in a winter tempest: Benn scored a miserable 28 net points with Konsa (1p), Schade (1p), and Manzambi (1p) all sinking! And in true Benn Mwangi fashion, he committed his FOURTH CONSECUTIVE BENCH CRIME by benching 9-point Dominic Calvert-Lewin! But here is the holiday kicker: BENN DEBUTED ON THE DEFAULTERS BLACKLIST AS INELIGIBLE! From treasury pirate to quarantined debtor in 28 points. Odysseus is stranded on Defaulter Island!",
            'verdict': "Verdict: Shipwrecked, Benched 9-pt DCL Again, and Welcomed into the Defaulter Ward",
        },
        # Rank 9: Aron Mangati
        {
            'name_match': 'Aron',
            'rank': 9,
            'net_pts': 26,
            'badge': '🧊 9TH PLACE (TARKOWSKI -4, BENCHED DCL 9P, FROZEN AT 26 PTS)',
            'title': "Aron Mangati - 'Arons' Freezes at 26 Pts, Eats Tarkowski -4, & Benches 9-pt DCL!",
            'body': "A bone-chilling horror show for the least creatively named team in East Africa! Aron's squad put up a pathetic 26 net points: Jack Grealish (1p), Rayan Cherki (1p), Donnarumma (2p), and the dreaded James Tarkowski MINUS FOUR (-4)! To add pure comedy to the tragedy, Aron left Dominic Calvert-Lewin's 9 points rotting on his substitutes' bench alongside 12 total bench points! Aron finished 9th, narrowly escaping the wooden spoon only because Dennis was busy setting world records in failure. A lump of coal for Arons!",
            'verdict': "Verdict: 26 Frozen Points, Tarkowski Sub-Zero Penalty, and Benched Striker Regret",
        },
        # Rank 10 on Pitch (Ineligible): Torque Dennis
        {
            'name_match': 'Dennis',
            'rank': 10,
            'net_pts': 24,
            'badge': '🤡 10TH ON PTS (THE 48-PT VERTICAL PLUNGE: FROM 1ST TO DEAD LAST)',
            'title': "Torque Dennis - 'DenniSkills' Plummets 48 Points from 1st to 10th in Historic 24-pt Disaster!",
            'body': "BEHOLD THE GREATEST VERTICAL NOSEDIVE IN FPL HISTORY! In GW 10, Dennis played his Bench Boost, scored 72 points, and won the league (forfeited due to fines). In GW 11, 'DenniSkills' demonstrated NEGATIVE SKILLS: he plummeted FORTY-EIGHT POINTS down to a league-worst, soul-crushing TWENTY-FOUR (24) POINTS! He started James Tarkowski (-4p), watched Calafiori (1p) and Mbeumo (1p) disappear, captained Haaland for 4 points, and benched Petrović (6p). And he is STILL FLAGGED AS INELIGIBLE FOR THE 5TH CONSECUTIVE WEEK! Dennis has won the Wooden Spoon, the Clown Crown, and the Lifetime Achievement Award in Self-Sabotage!",
            'verdict': "Verdict: Undisputed Crown Clown of the Season, 48-Point Drop to Rock Bottom (Ksh. 0.00)",
        },
    ]

    for idx, rdata in enumerate(roasts_data):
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
            order=idx + 1
        )

    export_edition_to_disk(edition)
    print(f"[SUCCESS] Gazette Issue #{edition.edition_number} for GW {gw.number} published and exported to news/editions/gw11.json successfully!")


if __name__ == '__main__':
    publish_gw11()
