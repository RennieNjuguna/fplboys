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


def publish_gw9():
    ensure_news_tables_exist()
    gw = Gameweek.objects.get(number=9)

    # 1. Update GameweekResult prize allocations:
    # 1st Eligible: Bright Ottore (80 net pts) = Ksh. 250.00
    # 2nd Eligible: Benn Mwangi (65 net pts) = Ksh. 167.00
    # 3rd Eligible: Aron Mangati (51 net pts, rolled past Dennis) = Ksh. 83.00
    # Flagged / Ineligible: Dennis (56p), Erick (41p), Chris (37p)
    payout_map = {
        'Bright': Decimal('250.00'),
        'Benn': Decimal('167.00'),
        'Aron': Decimal('83.00'),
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

    # 2. Build Broadsheet Content (Pre-International Break Ultimatum & Savage Roasts)
    headline = "PRE-BREAK JUDGMENT DAY: BRIGHT CONQUERS ON 80 PTS, DENNIS SURRENDERS CASH AS DEFAULTER, & CHRIS CRASHES BACK TO THE BASEMENT!"
    subheadline = "Issue #9 The Ultimatum: One week before a brutal 2-week international break exile, Dennis hands Aron Ksh. 83 in bronze cash, Benn's money-printing streak hits 3 weeks, and Chris's 7-peat debt reaches crisis levels."
    
    chief_editor = "The League Scribe & Chief Banter Executioner"
    weather_report = "100% chance of panic selling, freezing winds blowing into the Defaulter Ward, and a looming 14-day international break drought of despair."

    editorial_lead = (
        "Listen closely, gentlemen, because the hourglass is running out! "
        "Gameweek 10 kicks off this weekend, and immediately following it is a soul-crushing TWO-WEEK INTERNATIONAL BREAK where you will have 336 consecutive hours to stare at your red arrows, contemplate your life choices, and beg the bank for forgiveness! "
        "Gameweek 9 served as a savage reality check. At the summit, Bright Ottore ('Phill Me In FC') deployed his WILDCARD chip with lethal precision: despite stranding 20 points on his bench, Bright rode Jan Paul van Hecke's 15-point Spurs demolition to an 80-point destruction of the league to collect the Ksh. 250.00 jackpot! "
        "In 2nd place, Benn Mwangi ('Odysseus Reign') extended his unbelievable financial empire with 65 points, banking Ksh. 167.00—marking THREE CONSECUTIVE WEEKS of Benn collecting podium payouts (Ksh. 417 across 21 days)! "
        "Meanwhile, the comedy award goes to Torque Dennis: Dennis took a -4 hit, benched 16 points (including 11-point Verbruggen), finished 3rd on 56 points, ONLY TO WATCH HIS KSH. 83.00 BRONZE CASH HANDED TO ARON MANGATI BECAUSE HE REFUSES TO PAY HIS LEAGUE FINES! "
        "And what of King Chris? Last week's tragic 'champion' came crashing back to reality like a lead balloon, sinking straight into the basement tied for 9th on 37 points as a SEVEN-PEAT DEFAULTER! "
        "With every single manager captaining Erling Haaland for a miserable 4 points during Man City's 0-1 home shocker to Brighton, Gameweek 9 exposed the pretenders. "
        "Fix your squads for GW 10, settle your tabs with the treasurer, or prepare to freeze in the dark during the international break!"
    )

    bright = Member.objects.filter(manager_name__icontains="Bright").first()
    dennis = Member.objects.filter(manager_name__icontains="Dennis").first()

    king = bright
    king_reason = (
        "Bright Ottore deployed his WILDCARD with ruthless efficiency! Even while leaving 20 points rotting on his bench, Bright unleashed a 15-point masterclass from Jan Paul van Hecke, backed by De Cuyper (9p), Jackson (9p), and Evanilson (9p) to storm to 80 net points and pocket the Ksh. 250.00 championship payout!"
    )

    clown = dennis
    clown_reason = (
        "Torque Dennis put on a masterclass in financial humiliation! He took a -4 transfer hit, benched 16 points (including clean sheet hero Bart Verbruggen's 11 points), finished 3rd on the pitch with 56 points, and then watched the cashier hand his Ksh. 83.00 prize straight to Aron Mangati because he is FLAGGED on the defaulters ledger! Burning points, benching studs, and subsidizing your rivals is peak clown behavior!"
    )

    quote_of_the_week = "\"I took a minus-four hit, benched eleven points from my goalkeeper, finished third, and watched Aron walk away with my prize money because of an unpaid fine. At this point, I am literally Aron's personal sponsor.\" — Torque Dennis"
    quote_author = "Torque Dennis (DenniSkills & Aron Mangati's Financial Benefactor)"

    defaulter_roast = (
        "🚨 TREASURY WALL OF SHAME (GW 9 — THE THREE RECALCITRANTS): The defaulters ward has three permanent residents: Torque Dennis, Erick Muchira, and King Chris! "
        "Dennis gave away Ksh. 83 in cold cash to Aron Mangati because he couldn't be bothered to clear his M-Pesa ledger. "
        "Erick took a -4 hit, scraped together 41 points, and remained ineligible for the 3rd straight week. "
        "And King Chris has reached the mythological status of a SEVEN-PEAT DEFAULTER! Seven consecutive weeks of unpaid dues while tumbling from 1st to 9th place! "
        "WARNING TO THE DEFAULTERS: GW 10 is your final opportunity to clear your debts before the 14-day international break. If you enter the break in default, your names will be laminated on the Wall of Shame permanently!"
    )

    transfer_hit_roast = (
        "💥 THE HAALAND BLANK & THE -4 TRANSFER GRAVEYARD: Gameweek 9 was a bloodbath for transfer market gamblers! "
        "FOUR managers burned -4 hits: Dennis (56p), Samuel (43p), Erick (41p), and Marvin (41p)—and not a single one of them gained ground! "
        "To make matters worse, ALL TEN MANAGERS in the league captained Erling Haaland, watching in horror as Brighton walked into the Etihad and beat Man City 1-0, leaving Haaland on a pathetic 2 points (4 as captain)! "
        "Meanwhile, the benches were overflowing with stolen hauls: Bright benched 20 points (Verbruggen 11p, Gabriel 6p), Dennis benched 16 points (Verbruggen 11p), Renny benched 15 points, Marvin benched 14 points, and Marve benched 14 points (De Cuyper 9p)!"
    )

    classifieds = [
        {
            'title': "CHARITY RECEIPT: Dennis's Donation to Aron Mangati",
            'desc': "Official tax-deductible receipt for Torque Dennis, confirming the transfer of Ksh. 83.00 in 3rd place prize money to Aron Mangati courtesy of the FPL Boys Penal Code.",
            'contact': "Treasury Roll-Down Secretariat"
        },
        {
            'title': "HOTLINE: King Chris 7-Week Debt Recovery Service",
            'desc': "Have you gone seven straight gameweeks without paying your league dues? Did you plummet from 1st to 9th place in 7 days? Operators are standing by to take your apology.",
            'contact': "Call 0800-SEVEN-PEAT"
        },
        {
            'title': "AUCTION: Bart Verbruggen's Benched 11 Points",
            'desc': "Bart Verbruggen kept a clean sheet against Man City for 11 points. Both Bright Ottore (1st) and Torque Dennis (3rd) left him on the bench. Available for purchase by anyone with an IQ above 50.",
            'contact': "Brighton Benchwarmers Club"
        },
        {
            'title': "WARNING: 14-Day International Break Isolation Ward",
            'desc': "If your team flops in GW 10, there will be NO Premier League matches to save you for two entire weeks. Pack warm blankets and extra tissues.",
            'contact': "The League Coroner"
        }
    ]

    edition, created = RoastEdition.objects.update_or_create(
        gameweek=gw,
        defaults={
            'edition_number': 9,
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
            'net_pts': 80,
            'badge': '👑 1ST PLACE (WILDCARD MASTERPIECE & KSH. 250 CASH)',
            'title': "Bright Ottore - 'Phill Me In' Fires Wildcard to 80 Pts Despite 20 Benched Points!",
            'body': "Absolute domination from Bright Ottore! Bright pressed the nuclear WILDCARD button and produced the highest score of the gameweek with an astonishing 80 net points! Even while benching a criminal 20 points (including clean sheet monster Bart Verbruggen's 11 points and Gabriel's 6 points!), his starting XI was unstoppable: Jan Paul van Hecke (15 pts: goal, clean sheet, and 3 bonus in Spurs' 2-0 win over Palace), Maxim De Cuyper (9 pts), Nicolas Jackson (9 pts), Evanilson (9 pts), and Bernardo Silva (8 pts). Bright bags the 1st place jackpot of Ksh. 250.00 and takes his season earnings to Ksh. 667.00. The rest of the league was playing checkers while Bright was playing grandmaster chess!",
            'verdict': "Verdict: Wildcard King & Untouchable Matchday Champion (Ksh. 250.00)",
        },
        # Rank 2: Benn Mwangi
        {
            'name_match': 'Benn',
            'rank': 2,
            'net_pts': 65,
            'badge': '🥈 2ND PLACE (THE 3-WEEK CASH PRINTING MACHINE)',
            'title': "Benn Mwangi - 'Odysseus Reign' Hits 65 Pts to Secure 3rd Consecutive Cash Payout!",
            'body': "Someone investigate Benn Mwangi for financial witchcraft! In GW 7, Benn won cash from 6th place. In GW 8, Benn won cash with a -2 Cole Palmer captain. In GW 9, Benn didn't need roll-downs or luck—he took 2nd place outright with 65 points on pure tactical merit! Starting Bart Verbruggen (11 pts in Brighton's 1-0 stunner at City), Ezri Konsa (10 pts in Arsenal's clean sheet at Anfield), Morgan Rogers (9 pts), and Evanilson (9 pts), Benn comfortably collected another Ksh. 167.00 in silver cash. Benn has now banked Ksh. 417.00 in three weeks. From serial bench criminal to the league's top earner, Benn is laughing all the way to the bank!",
            'verdict': "Verdict: 3 Consecutive Podiums, Ksh. 417 Banked, The Hottest Manager in Town (Ksh. 167.00)",
        },
        # Rank 3 on Pitch (Ineligible): Torque Dennis
        {
            'name_match': 'Dennis',
            'rank': 3,
            'net_pts': 56,
            'badge': '💸 3RD ON PTS (THE KSH. 83 CHARITY DONOR & BENCH CLOWN)',
            'title': "Torque Dennis - 'DenniSkills' Takes -4, Benches 16 Pts, & Hands Ksh. 83 to Aron!",
            'body': "Ladies and gentlemen, give a standing ovation to our resident philanthropist! Dennis burned a -4 transfer hit, amassed 56 net points with De Cuyper (9p), Rogers (9p), Jackson (9p), and Evanilson (9p), and finished 3rd on the pitch. But on his bench sat 16 points—headlined by Bart Verbruggen's 11-point masterclass! And when Dennis stepped up to collect his Ksh. 83.00 bronze prize, the cashier slammed the window shut: Dennis is FLAGGED FOR UNPAID FINES FOR THE 3RD CONSECUTIVE WEEK! His Ksh. 83 cash was stripped from his hands and gifted directly to Aron Mangati! Dennis literally burned 4 points and paid entry fees to sponsor Aron's weekend. True comedy gold!",
            'verdict': "Verdict: Crown Clown of GW 9, 16 Benched Pts, and Aron Mangati's Personal ATM",
        },
        # Rank 4 on Pitch, 3rd Eligible: Aron Mangati
        {
            'name_match': 'Aron',
            'rank': 4,
            'net_pts': 51,
            'badge': '🥉 3RD ELIGIBLE (THE ROLL-DOWN HEIST REDEMPTION)',
            'title': "Aron Mangati - 'Arons' Scores 51 Pts & Snatches Dennis's Confiscated Bronze Cash!",
            'body': "Sweet, sweet redemption for Aron Mangati! After weeks of gut-wrenching heartbreak (missing cash by 1 point in GW 6, sinking to 30 points in GW 8), the FPL gods finally smiled on him. Aron put together a disciplined 51 net points without hits, riding De Cuyper (9p), Rogers (9p), Jackson (9p), Palmer (8p), and Tarkowski (6p). While Dennis finished 5 points ahead on the pitch, Dennis's unpaid fine meant the bronze medal rolled straight down into Aron's pocket for Ksh. 83.00! Aron breaks his dry spell and sends a warm thank-you card to Dennis's unpaid M-Pesa account!",
            'verdict': "Verdict: Righteous Cash Collector, Beneficiary of Dennis's Arrears (Ksh. 83.00)",
        },
        # Rank 5: Samuel Wambua
        {
            'name_match': 'Samuel',
            'rank': 5,
            'net_pts': 43,
            'badge': '📉 5TH PLACE (ANOTHER -4 HIT & MID-TABLE STAGNATION)',
            'title': "Samuel Wambua - 'maggry shiners' Burns -4 Hit to Crawl to 43 Pts in 5th Place",
            'body': "The hangover continues for the former league bully. After his historic 4-week cash spree ended in GW 8, Samuel tried to force his way back onto the podium by taking an aggressive -4 transfer hit. It backfired completely: beyond De Cuyper (9p), Rogers (9p), and Evanilson (9p), his squad deserted him. Tzolakis (1p), Bogle (1p), Mbeumo (1p), and captain Haaland (4p) dragged his total down to 43 net points. Back-to-back weeks without prize money for maggry shiners—with GW 10 representing his final chance to right the ship before the 2-week break!",
            'verdict': "Verdict: Second Straight Blank Week, The Fear Factor Has Evaporated",
        },
        # Tied Rank 6 on Pitch (Ineligible): Erick Muchira
        {
            'name_match': 'Erick',
            'rank': 6,
            'net_pts': 41,
            'badge': '🚨 TIED 6TH ON PTS (-4 HIT, BENCHED CALAFIORI, 3-PEAT DEFAULTER)',
            'title': "Erick Muchira - 'mambaaa' Takes -4 Hit, Benches Calafiori (6p), & Stays Locked in Debt",
            'body': "Erick is in full crisis mode! In GW 7, he lost cash due to default. In GW 8, he lost cash due to default. In GW 9, Erick burned a -4 hit, benched Riccardo Calafiori's 6-point Arsenal clean sheet, watched Tzolakis (1p), Bogle (1p), and Mbeumo (1p) flop, and crawled to 41 net points in tied-6th place. Most damning of all: ERICK IS FLAGGED FOR THE 3RD CONSECUTIVE WEEK! He couldn't win money if he tried. With the international break looming, Erick needs to find his tactical compass and his M-Pesa PIN immediately!",
            'verdict': "Verdict: Self-Inflicted -4 Penalty, Benched Points, and Permanent Defaulter Status",
        },
        # Tied Rank 6 on Pitch: Marvin Owino
        {
            'name_match': 'Marvin',
            'rank': 6,
            'net_pts': 41,
            'badge': '📉 TIED 6TH PLACE (DON BOSCO -4 HIT & 14 BENCH PTS COLLAPSE)',
            'title': "Marvin Owino - Church of Don Bosco Burned by -4 Hit & 14 Benched Points!",
            'body': "The collection plate at Don Bosco came back nearly empty this Sunday! Fresh off claiming the Ksh. 250 jackpot in GW 8, Marvin made a rare unforced error: taking a -4 transfer hit and leaving 14 points on his substitutes' bench (Vuskovic 6p, Calafiori 6p, King 2p)! On the pitch, Isak (2p), Cherki (1p), Groß (2p), and captain Haaland (4p) failed to fire, plunging Marvin down to 41 net points in tied-6th. Marvin has banked Ksh. 666 across the season, but this stinker reminds him that pride comes before the fall. GW 10 is redemption time before the 14-day holiday!",
            'verdict': "Verdict: Luxury Bench Hoarding & Costly -4 Hit Halts the Don Bosco Empire",
        },
        # Tied Rank 6 on Pitch: Renny Muragu
        {
            'name_match': 'Renny',
            'rank': 6,
            'net_pts': 41,
            'badge': '🪑 TIED 6TH PLACE (15 BENCH PTS STRANDED ON THE PINE)',
            'title': "Renny Muragu - 'The Young Ones' Strands 15 Bench Pts & Slumps to 41 Points",
            'body': "Renny Muragu's supernatural jam finally ran out! After miraculously claiming podium cash from 6th place with 36 points in GW 8, Renny got zero charity this week. He stranded a massive 15 points on his bench—including James Kinsky's 6 points and Calafiori's 6 points! Meanwhile, his starting outfielders Calvert-Lewin (2p), Tzolakis (1p), Cherki (1p), and Tavernier (3p) staged a complete walkout. Renny finishes tied for 6th on 41 points. When you leave 15 points on your bench, you deserve to spend the upcoming international break in solitary confinement!",
            'verdict': "Verdict: The Jam Has Spoiled, 15 Bench Points Rotting in Mid-Table",
        },
        # Tied Rank 9 on Pitch (Ineligible): King Chris
        {
            'name_match': 'Chris',
            'rank': 9,
            'net_pts': 37,
            'badge': '🤡 TIED 9TH ON PTS (FROM FIRST TO WORST: THE 7-PEAT DEFAULTER)',
            'title': "King Chris - The Painter Crashes from 1st to 9th, Benches Calafiori, and Hits 7-Peat Default!",
            'body': "THE FAIRY TALE IS DEAD, BURIED, AND ROTTING! Seven days ago, King Chris scored 53 points and won GW 8 (only to have his money seized). In GW 9, the clock struck midnight and Chris turned straight back into a pumpkin: 37 net points, tied for DEAD LAST! He benched Calafiori's 6 points, watched Egan (1p), Cherki (1p), Kostoulas (2p), and Isak (2p) implode, and captained Haaland for 4 points. And for the historic milestone: KING CHRIS HAS ACHIEVED THE UNPRECEDENTED SEVEN-PEAT OF SHAME! Seven consecutive weeks of dodging the treasurer! From champion to the bottom of the trash heap in 168 hours. Unrivaled comedy!",
            'verdict': "Verdict: Flash in the Pan Snuffed Out, Relegation Resident, and 7-Week Debt Legend",
        },
        # Tied Rank 9 on Pitch: Marve Mathingu
        {
            'name_match': 'Marve',
            'rank': 9,
            'net_pts': 37,
            'badge': '💀 TIED 9TH PLACE (14 BENCH PTS: BENCHED 9-PT DE CUYPER!)',
            'title': "Marve Mathingu - 'Marve of the Match' Benches De Cuyper (9p) & Sinks to 37 Points!",
            'body': "A post-Wildcard hangover of catastrophic proportions! Marve overhauled his squad with a Wildcard in GW 8, and in GW 9 he rewarded himself by BENCHING MAXIM DE CUYPER (9 PTS) alongside 14 total bench points! On the pitch, Marve started Cherki (1p), Guéhi (0p in Palace's 0-2 loss to Spurs), and Senesi (0p), dragging his score down to 37 net points and a share of the wooden spoon alongside King Chris. Marve has spent practically the entire season in the bottom two. If GW 10 doesn't produce a miracle, Marve faces 14 days of relentless psychological torment over the international break!",
            'verdict': "Verdict: Benched De Cuyper, Started Two 0-Pointers, Dead Last Basement Co-Owner",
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
    print(f"[SUCCESS] Gazette Issue #{edition.edition_number} for GW {gw.number} published and exported to news/editions/gw9.json successfully!")


if __name__ == '__main__':
    publish_gw9()
