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


def publish_gw10():
    ensure_news_tables_exist()
    gw = Gameweek.objects.get(number=10)

    # 1. Update GameweekResult prize allocations:
    # 1st Eligible: Marvin Owino (68 net pts, rolled from Dennis) = Ksh. 250.00
    # 2nd Eligible: Marve Mathingu (67 net pts) = Ksh. 167.00
    # 3rd Eligible: Bright Ottore (64 net pts) = Ksh. 83.00
    # Flagged / Ineligible: Dennis (72p), Erick (51p), Samuel (48p), Chris (45p)
    payout_map = {
        'Marvin': Decimal('250.00'),
        'Marve': Decimal('167.00'),
        'Bright': Decimal('83.00'),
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

    # 2. Build Broadsheet Content (International Break Lock-in & Savage Roasts)
    headline = "BREAK-TIME BLOODFEUD: DENNIS BURNS BENCH BOOST FOR 1ST PLACE & GETS KSH. 0, MARVE'S 22-PT ODEGAARD CAPTAIN CASHES, & CHRIS HITS 8-PEAT DEBT!"
    subheadline = "Issue #10 International Break Autopsy: Dennis donates Ksh. 250 to Don Bosco, Samuel's 22-pt bench horror on a Free Hit, Marve's solitary genius, and 14 days of purgatory for 4 defaulters."
    
    chief_editor = "The League Scribe & Chief Banter Executioner"
    weather_report = "Sub-zero blizzard conditions in the Defaulter Ward, sunny skies and champagne flutes over Don Bosco, and a dark 14-day international break drought of despair."

    editorial_lead = (
        "AND DOWN GOES THE SHUTTER! The final whistle of Gameweek 10 has sounded, and our managers have officially been locked inside the 14-day (336-hour) International Break Torture Chamber! "
        "There are no Premier League games to heal your wounded pride. There are no midweek fixtures to salvage your rank. You must now marinate in your own tactical incompetence until the end of November! "
        "Gameweek 10 was a theater of pure unhinged delirium. At the top of the pitch, Torque Dennis ('DenniSkills') played his BENCH BOOST chip and conquered the entire league with 72 points... "
        "ONLY TO HAVE HIS ENTIRE KSH. 250.00 CHAMPIONSHIP JACKPOT CONFISCATED AT THE CASH REGISTER BECAUSE HE HAS DODGED HIS LEAGUE FINES FOR FOUR CONSECUTIVE WEEKS! "
        "Dennis has now burned his Triple Captain in GW 7 and his Bench Boost in GW 10—finishing top two in both—and walked away with exactly ZERO SHILLINGS! "
        "The confiscated jackpot rolled straight into the lap of Marvin Owino ('Church of Don Bosco'), who pocketed Ksh. 250.00 on 68 points to take his all-time league earnings past Ksh. 916! "
        "Meanwhile, the tactical redemption of the millennium belongs to Marve Mathingu ('Marve of the Match'): while all nine of his rivals blindly captained Erling Haaland for 4 points during Man City's 1-3 humiliation at Nottingham Forest, Marve was the ONLY manager in the league with the courage to captain Martin Odegaard for a colossal 22 points (11 x 2), storming from the basement to 2nd place cash (Ksh. 167.00)! "
        "Taking 3rd place cash (Ksh. 83.00), Bright Ottore continued his podium residency with 64 points. "
        "And what of our defaulters? Samuel Wambua played his FREE HIT chip, benched 22 points, finished 9th, and got flagged as ineligible! "
        "While King Chris finished dead last on 45 points to cement his historic EIGHT-PEAT OF SHAME! Enjoy the two-week winter freeze, gentlemen!"
    )

    marve = Member.objects.filter(manager_name__icontains="Marve").first()
    dennis = Member.objects.filter(manager_name__icontains="Dennis").first()

    king = marve
    king_reason = (
        "A tactical masterstroke for the ages! While 9 out of 10 managers in the league brainlessly captained Erling Haaland for 4 points, Marve was the lone prophet who gave the armband to Martin Odegaard for 22 points (11 x 2) against Hull City, escaping months of basement torment to seize 2nd place cash (Ksh. 167.00)!"
    )

    clown = dennis
    clown_reason = (
        "The undisputed Crown Clown of the 2026/27 season! Dennis activated his precious BENCH BOOST chip, outscored all 9 rivals with 72 net points, and finished 1st in the league... ONLY TO FORFEIT THE ENTIRE KSH. 250.00 JACKPOT TO DON BOSCO BECAUSE HE REFUSES TO PAY HIS LEAGUE FINES! Burning chips to fund your rivals is peak clinical delusion!"
    )

    quote_of_the_week = "\"I used my Triple Captain in GW 7 and finished 2nd: zero shillings. I used my Bench Boost in GW 10 and finished 1st: zero shillings. At this rate, I am going to win the league title and receive a fine notice instead of a trophy.\" — Torque Dennis"
    quote_author = "Torque Dennis (DenniSkills & Permanent BBQ Meat Sponsor)"

    defaulter_roast = (
        "🚨 TREASURY WALL OF SHAME (GW 10 — THE 4-MAN PRISON WARD): The International Break quarantine has trapped four managers behind bars! "
        "1. Torque Dennis: 72 points, 1st on pitch, burned Bench Boost, forfeited Ksh. 250.00 to Marvin. "
        "2. Samuel Wambua: Burned his Free Hit chip, benched 22 points, crashed to 9th, and made his grand debut on the defaulters blacklist! "
        "3. Erick Muchira: 51 points, 4th straight week in default, benched Groß (10p) and Calafiori (6p). "
        "4. King Chris: The mythological EIGHT-PEAT DEFAULTER! Eight consecutive weeks of dodging M-Pesa while anchored dead last on 45 points. "
        "You now have 336 hours of international break silence to clear your debts. Pay the treasurer, or your squads will be auctioned off for goat stew!"
    )

    transfer_hit_roast = (
        "💥 THE CHIP DISASTER & HAALAND CAPTAINCY GRAVEYARD: Gameweek 10 was a graveyard of burned chips and sheep mentalities! "
        "Two massive chips were fired: Dennis burned his Bench Boost for 1st place and got zero cash, while Samuel Wambua fired his FREE HIT chip only to score 48 points and leave a soul-crushing TWENTY-TWO POINTS on his bench (Groß 10p, Calafiori 6p, Hall 4p, Kinsky 2p)! "
        "Meanwhile, 9 OUT OF 10 MANAGERS blindly captained Erling Haaland, watching Nottingham Forest dismantle Man City 3-1 with Liam Delap scoring twice, leaving Haaland on a miserable 2 points (4 as captain). "
        "Only Marve Mathingu had the galaxy brain to captain Martin Odegaard for 22 points!"
    )

    classifieds = [
        {
            'title': "AUCTION: Dennis's Donated Bench Boost Jackpot",
            'desc': "Ksh. 250.00 in first-place prize money, earned on the pitch with 72 points and forfeited instantly by Torque Dennis. Proudly accepted by Church of Don Bosco.",
            'contact': "Don Bosco Treasury Vault"
        },
        {
            'title': "FIRE SALE: Samuel Wambua's 22 Benched Free Hit Points",
            'desc': "Includes 10-point Pascal Groß and 6-point Calafiori. Perfectly fresh, never used during Samuel's 48-point Free Hit disaster. Contact: maggry shiners subs bench.",
            'contact': "Call 0800-FREE-HIT-FLOP"
        },
        {
            'title': "MUSEUM EXHIBIT: King Chris's 8-Week Unpaid Tab",
            'desc': "Tourists welcome to view the longest-running debt ledger in fantasy football history. Eight straight weeks of zero M-Pesa activity. Free admission.",
            'contact': "The Painter Debt Museum"
        },
        {
            'title': "SURVIVAL GUIDE: 336 Hours of International Break Solitude",
            'desc': "Mandatory reading for managers in the bottom five. Includes tips on surviving without FPL, explaining red arrows to your family, and finding your M-Pesa PIN.",
            'contact': "League Counseling Hotline"
        }
    ]

    edition, created = RoastEdition.objects.update_or_create(
        gameweek=gw,
        defaults={
            'edition_number': 10,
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
        # Rank 1 on Pitch (Ineligible): Torque Dennis
        {
            'name_match': 'Dennis',
            'rank': 1,
            'net_pts': 72,
            'badge': '🤡 1ST ON PTS (BENCH BOOST SQUANDERED & KSH. 250 DONATED)',
            'title': "Torque Dennis - 'DenniSkills' Plays Bench Boost to Win GW 10 & Donates Ksh. 250 to Don Bosco!",
            'body': "THE GREATEST COMEDY OF THE 2026/27 SEASON! Torque Dennis pulled out his nuclear BENCH BOOST chip and played a blinder: Martin Odegaard (11p), Nicolas Jackson (11p), Evanilson (9p), Maxim De Cuyper (6p), Calafiori (6p), and Petrović (6p) pushed him to 72 net points to win Gameweek 10 outright! But did Dennis pop the champagne and bank his Ksh. 250.00? NO! Because Dennis is FLAGGED ON THE DEFAULTERS LIST FOR THE 4TH CONSECUTIVE WEEK! The treasurer locked the vault, stamped 'INELIGIBLE' on his forehead, and handed his Ksh. 250.00 first-place jackpot straight to Marvin Owino! Dennis has now burned his Triple Captain in GW 7 and his Bench Boost in GW 10, won the gameweek, and walked away with zero shillings. A true saint of African philanthropy!",
            'verdict': "Verdict: Crown Clown of GW 10, Bench Boost Wasted, and Marvin's Sugar Daddy (Ksh. 0.00)",
        },
        # Rank 2 on Pitch, 1st Eligible: Marvin Owino
        {
            'name_match': 'Marvin',
            'rank': 2,
            'net_pts': 68,
            'badge': '👑 1ST ELIGIBLE (THE KSH. 916 DON BOSCO CONQUEROR)',
            'title': "Marvin Owino - Church of Don Bosco Scoops Dennis's Jackpot to Surpass Ksh. 916 Season Loot!",
            'body': "The church of Don Bosco is officially the richest institution in the republic! Marvin put on a clinic: Luka Vuskovic (12 pts with an assist and clean sheet in Brighton's 2-0 win over Brentford), Nicolas Jackson (11 pts in the 4-4 Villa thriller), Pascal Groß (10 pts), Alexander Isak (8 pts), and De Cuyper (6 pts) guided him to 68 net points. While Dennis edged him on the pitch with a chip, Dennis's unpaid fines handed Marvin the 1st place crown and the Ksh. 250.00 jackpot! That catapults Marvin's season winnings to an unbelievable KSH. 916.68! While four defaulters spend the international break in financial agony, Marvin is sipping cocktails in the VIP lounge.",
            'verdict': "Verdict: Promoted Champion, Master of Financial Discipline & League King (Ksh. 250.00)",
        },
        # Rank 3 on Pitch, 2nd Eligible: Marve Mathingu
        {
            'name_match': 'Marve',
            'rank': 3,
            'net_pts': 67,
            'badge': '🎯 2ND ELIGIBLE (THE 22-PT ODEGAARD CAPTAINCY MASTERSTROKE)',
            'title': "Marve Mathingu - 'Marve of the Match' Outsmarts the Entire League with 22-pt Odegaard Captain!",
            'body': "LADIES AND GENTLEMEN, BOW DOWN TO THE TACTICIAN OF THE WEEK! While nine out of ten managers in the league brainlessly followed each other off a cliff by captaining Erling Haaland for 4 points during City's 1-3 shocker to Forest, Marve was the ONLY MANAGER IN THE ENTIRE LEAGUE who gave the armband to Martin Odegaard! Odegaard delivered 11 points (22 as captain) with a goal and clean sheet against Hull City! Backed by Rayan Cherki (9p), Evanilson (9p), David Raya (6p), and Calafiori (6p), Marve hit 67 net points. Escaping months of basement misery, Marve takes 2nd place cash (Ksh. 167.00) into the international break with his head held high!",
            'verdict': "Verdict: Tactical Genius of the Matchday & Silver Cash Victor (Ksh. 167.00)",
        },
        # Rank 4 on Pitch, 3rd Eligible: Bright Ottore
        {
            'name_match': 'Bright',
            'rank': 4,
            'net_pts': 64,
            'badge': '🥉 3RD ELIGIBLE (THE PODIUM RESIDENCY CONTINUES)',
            'title': "Bright Ottore - 'Phill Me In' Scores 64 Pts & Collects 3rd Place Cash into the Break!",
            'body': "Bright Ottore continues his march of terror! Fresh off winning GW 9 with 80 points (Ksh. 250), Bright maintained his form with 64 net points: Nicolas Jackson (11p), Pascal Groß (10p), Evanilson (9p), Gabriel (8p), and Verbruggen (6p). On the pitch, he was 4th. But with Dennis disqualified ahead of him, Bright rolled right onto the podium for Ksh. 83.00! That is Ksh. 333.00 collected across the last two weeks, pushing his season loot to Ksh. 750.00. Bright enters the 14-day break as the second-richest manager in the league!",
            'verdict': "Verdict: Relentless Podium Collector & Bronze Beneficiary (Ksh. 83.00)",
        },
        # Rank 5: Renny Muragu
        {
            'name_match': 'Renny',
            'rank': 5,
            'net_pts': 56,
            'badge': '🪑 5TH PLACE (16 BENCH PTS STRANDED ONCE AGAIN)',
            'title': "Renny Muragu - 'The Young Ones' Benches 16 Points to Miss the Money by 8 Points",
            'body': "Renny is developing a dangerous addiction to bench hoarding. For the second consecutive gameweek, Renny stranded a mountain of points on his substitutes' bench: Rayan Cherki (9 pts) and Tzolakis (6 pts) wasted on the pine! On the pitch, Nicolas Jackson (11p), Groß (10p), and Evanilson (9p) did their best, but starting James Kinsky (2p), James Tarkowski (2p), and Josko Gvardiol (0p) capped his total at 56 points. With the podium cutoff at 64 points, Renny enters the 14-day break with empty pockets and a bench full of regrets.",
            'verdict': "Verdict: Chronic Bench Hoarder Enters 14-Day Purgatory in Mid-Table",
        },
        # Rank 6: Benn Mwangi
        {
            'name_match': 'Benn',
            'rank': 6,
            'net_pts': 54,
            'badge': '📉 6TH PLACE (THE 3-WEEK CASH STREAK FINALLY SNAPS)',
            'title': "Benn Mwangi - 'Odysseus Reign' Snapped at 54 Pts After 3 Glorious Weeks of Cash",
            'body': "All good things must come to an end. After taking the treasury for a wild ride over the last three weeks (Ksh. 83 in GW 7, Ksh. 167 in GW 8, Ksh. 167 in GW 9 = Ksh. 417 banked), Benn's luck finally ran dry. Beyond Pascal Groß (10p), Evanilson (9p), and Konsa (8p), Benn got let down by Manzambi (2p), Ndiaye (2p), Schade (1p), and captain Haaland (4p). Finishing 6th on 54 points, Benn misses the cash for the first time in a month. Still, with Ksh. 417 in his bank account, Benn will sleep like a baby during the 2-week international break.",
            'verdict': "Verdict: Legendary Cash Run Pauses, Still Rich Enough to Enjoy the Break",
        },
        # Rank 7 on Pitch (Ineligible): Erick Muchira
        {
            'name_match': 'Erick',
            'rank': 7,
            'net_pts': 51,
            'badge': '🚨 7TH ON PTS (16 BENCH PTS & 4-PEAT DEFAULTER STALEMATE)',
            'title': "Erick Muchira - 'mambaaa' Benches Groß (10p) & Stays Locked in Defaulter Solitary",
            'body': "Erick's nightmare continues unabated. In GW 10, Erick put together 51 points—led by Enzo Le Fée (11p), Jayden Bogle (7p), and Tzolakis (6p). But on his bench sat SIXTEEN POINTS: Pascal Groß (10 pts) and Riccardo Calafiori (6 pts) stranded on the pine! And to seal his fate before the long break: ERICK IS FLAGGED FOR THE 4TH CONSECUTIVE WEEK! Zero prize eligibility, 16 benched points, and 336 hours of international break isolation to think about why he hasn't paid his dues.",
            'verdict': "Verdict: Four Weeks of Continuous Debt, 16 Benched Points, Zero Redemption",
        },
        # Rank 8: Aron Mangati
        {
            'name_match': 'Aron',
            'rank': 8,
            'net_pts': 49,
            'badge': '🧊 8TH PLACE (POST-PODIUM DROP TO 49 POINTS)',
            'title': "Aron Mangati - 'Arons' Slumps to 49 Pts After Last Week's Bronze Triumph",
            'body': "A brief taste of glory followed by an icy plunge. Fresh off claiming Dennis's forfeited bronze cash in GW 9 (Ksh. 83), Aron couldn't keep the momentum going into GW 10. Nicolas Jackson (11p), Cherki (9p), and De Cuyper (6p) fought hard, but Virgil van Dijk (4p), Morgan Rogers (2p), Calvert-Lewin (2p), and Donnarumma (1p) dragged him down to 49 net points. Aron enters the international break in 8th place, looking forward to two weeks of squad rebuilding.",
            'verdict': "Verdict: Back Down to Earth, Midfield Stalls at 49 Points",
        },
        # Rank 9 on Pitch (Ineligible): Samuel Wambua
        {
            'name_match': 'Samuel',
            'rank': 9,
            'net_pts': 48,
            'badge': '🤡 9TH ON PTS (THE 22-PT BENCH FREE HIT HORROR & DEFAULTER DEBUT)',
            'title': "Samuel Wambua - 'maggry shiners' Free Hits for 48 Pts, Benches 22 Pts, & Lands on Defaulter Ledger!",
            'body': "BEHOLD THE ULTIMATE FREE HIT DISASTER! Samuel Wambua used his most precious chip—the FREE HIT—with the ability to pick any 15 players in the Premier League. The result? A soul-destroying 48 net points in 9th place! And look at his subs bench: SAMUEL BENCHED TWENTY-TWO POINTS (Groß 10p, Calafiori 6p, Hall 4p, Kinsky 2p)! If that wasn't embarrassing enough, Samuel made his official debut on the TREASURY WALL OF SHAME as an INELIGIBLE DEFAULTER! A burned Free Hit, 22 benched points, 9th place, and an unpaid fine. A complete systemic collapse!",
            'verdict': "Verdict: Free Hit Catastrophe, 22 Bench Points, and Blacklisted in the Defaulter Ward",
        },
        # Rank 10 on Pitch (Ineligible): King Chris
        {
            'name_match': 'Chris',
            'rank': 10,
            'net_pts': 45,
            'badge': '🤡 10TH ON PTS (THE HISTORIC EIGHT-PEAT DEFAULTER & DEAD LAST)',
            'title': "King Chris - The Painter Hits the Historic 8-Peat Default & Finishes Dead Last!",
            'body': "LADIES AND GENTLEMEN, STAND FOR THE UNDISPUTED PATRON SAINT OF DEBT! King Chris has done the unthinkable: an EIGHT-PEAT OF SHAME! Eight consecutive gameweeks without paying a single shilling of league dues! And to celebrate this momentous achievement, Chris posted a league-worst 45 net points to finish DEAD LAST in 10th place! Cherki (9p) and Isak (8p) tried to mount a rescue, but Calafiori's 6 points on his bench and duds across the board sealed his wooden spoon. Two entire weeks of international break silence await the painter. Settle your debt, Chris!",
            'verdict': "Verdict: Permanent Wooden Spoon Owner, Eight Weeks in Default, The Ultimate Legend of Debt",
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
    print(f"[SUCCESS] Gazette Issue #{edition.edition_number} for GW {gw.number} published and exported to news/editions/gw10.json successfully!")


if __name__ == '__main__':
    publish_gw10()
