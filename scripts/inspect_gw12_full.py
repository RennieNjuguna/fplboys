import os
import sys
import django
import requests
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fpl_boys.settings')
django.setup()

from league.services.fpl_client import FPLSyncService, HEADERS
from league.models import Member, GameweekResult, Gameweek
from league.services.payout_engine import is_member_eligible_for_prize
from treasury.services.reconciliation import compute_league_ledger
from news.models import RoastEdition


def safe_ascii(text):
    return str(text).encode('ascii', 'replace').decode('ascii')


def inspect_gw12():
    s = FPLSyncService()
    bootstrap = s.fetch_bootstrap()
    teams = {t['id']: t['name'] for t in bootstrap['teams']}
    team_shorts = {t['id']: t['short_name'] for t in bootstrap['teams']}
    players = {p['id']: p for p in bootstrap['elements']}

    # 1. Official Fixtures
    fixtures_resp = requests.get(
        'https://fantasy.premierleague.com/api/fixtures/?event=12',
        headers=HEADERS,
        timeout=15,
    ).json()
    print("=================== OFFICIAL GW 12 FIXTURES & SCORES ===================")
    for f in fixtures_resp:
        h_name = safe_ascii(teams.get(f['team_h'], f"Team {f['team_h']}"))
        a_name = safe_ascii(teams.get(f['team_a'], f"Team {f['team_a']}"))
        h_score = f.get('team_h_score', 0)
        a_score = f.get('team_a_score', 0)
        print(f"  {h_name} {h_score} - {a_score} {a_name} (Finished: {f.get('finished')})")

    # 2. Live stats
    live_resp = s.fetch_event_live(12)
    live_stats = {el['id']: el for el in live_resp.get('elements', [])}

    print("\n=================== TOP PERFORMING PLAYERS IN GW 12 ===================")
    top_players = []
    disaster_players = []
    for el_id, el_data in live_stats.items():
        p_info = players.get(el_id, {})
        stats = el_data.get('stats', {})
        pts = stats.get('total_points', 0)
        mins = stats.get('minutes', 0)
        goals = stats.get('goals_scored', 0)
        assists = stats.get('assists', 0)
        cs = stats.get('clean_sheets', 0)
        bonus = stats.get('bonus', 0)
        rc = stats.get('red_cards', 0)
        og = stats.get('own_goals', 0)
        pm = stats.get('penalties_missed', 0)
        ps = stats.get('penalties_saved', 0)
        gc = stats.get('goals_conceded', 0)
        t_short = team_shorts.get(p_info.get('team'), '')
        p_name = safe_ascii(p_info.get('web_name', f"Player {el_id}"))
        top_players.append((p_name, t_short, pts, goals, assists, cs, bonus, mins, ps))
        if mins > 0 and pts <= 0:
            disaster_players.append((p_name, t_short, pts, rc, og, pm, gc, mins))

    top_players.sort(key=lambda x: x[2], reverse=True)
    for p in top_players[:25]:
        print(
            f"  {p[0]} ({p[1]}): {p[2]} pts | G:{p[3]} A:{p[4]} CS:{p[5]} B:{p[6]} PS:{p[8]} Min:{p[7]}"
        )

    print("\n=================== NOTABLE ZERO/NEGATIVE SCORERS IN GW 12 ===================")
    disaster_players.sort(key=lambda x: x[2])
    for d in disaster_players[:25]:
        print(f"  {d[0]} ({d[1]}): {d[2]} pts | RC:{d[3]} OG:{d[4]} PenMiss:{d[5]} GC:{d[6]} Min:{d[7]}")

    # 3. Ledger audit across GW1-GW12
    print("\n=================== TREASURY & STREAK AUDIT (GW1-GW12) ===================")
    ledger = compute_league_ledger(max_gws=12)
    gw12 = Gameweek.objects.get(number=12)
    gw11 = Gameweek.objects.get(number=11)

    for row in ledger['rows']:
        m = row['member']
        gw12_cell = next((c for c in row['cells'] if c['gw_number'] == 12), None)
        # Check consecutive defaulters / overdue / late up to GW12
        cells_by_gw = {c['gw_number']: c for c in row['cells']}
        status_history = [f"GW{g}:{cells_by_gw[g]['status']}" for g in range(1, 13) if g in cells_by_gw]
        eligible_gw12 = is_member_eligible_for_prize(m, gw12)
        print(
            f"  {safe_ascii(m.manager_name)} ({safe_ascii(m.team_name)}): "
            f"GW12_Eligible={eligible_gw12} | OverdueDue=Ksh.{row['overdue_due']} | "
            f"TotalPrizes=Ksh.{row['total_prizes']} | NetP/L=Ksh.{row['net_pl']}"
        )
        print(f"     History: {' | '.join(status_history)}")

    # 4. Manager squads, transfers, comparison with GW11
    print("\n=================== GW 12 SQUAD, TRANSFERS & MANAGER AUDIT ===================")
    res_list = list(
        GameweekResult.objects.filter(gameweek=gw12)
        .select_related('member')
        .order_by('league_rank', '-gw_points', 'overall_rank')
    )
    gw11_results = {
        r.member_id: r for r in GameweekResult.objects.filter(gameweek=gw11).select_related('member')
    }

    manager_summaries = []
    for r in res_list:
        m = r.member
        picks = s.fetch_entry_picks(m.fpl_entry_id, 12)
        hist = picks.get('entry_history', {})
        pts = hist.get('points', r.gw_points)
        hits = hist.get('event_transfers_cost', r.transfer_cost)
        net = pts - hits
        chip = picks.get('active_chip') or "None"
        transfers_count = hist.get('event_transfers', 0)
        bench_pts = hist.get('points_on_bench', 0)

        # Fetch transfers list for GW12
        try:
            tr_resp = requests.get(
                f"https://fantasy.premierleague.com/api/entry/{m.fpl_entry_id}/transfers/",
                headers=HEADERS,
                timeout=15,
            ).json()
            gw12_transfers = [t for t in tr_resp if t.get('event') == 12]
        except Exception:
            gw12_transfers = []

        tr_strs = []
        for t in gw12_transfers:
            p_in_id = t.get('element_in')
            p_out_id = t.get('element_out')
            p_in = safe_ascii(players.get(p_in_id, {}).get('web_name', p_in_id))
            p_out = safe_ascii(players.get(p_out_id, {}).get('web_name', p_out_id))
            p_in_pts = live_stats.get(p_in_id, {}).get('stats', {}).get('total_points', 0)
            p_out_pts = live_stats.get(p_out_id, {}).get('stats', {}).get('total_points', 0)
            tr_strs.append(f"OUT {p_out} ({p_out_pts}p) -> IN {p_in} ({p_in_pts}p)")

        cap_str = ""
        vice_str = ""
        starters = []
        bench = []

        for p in picks.get('picks', []):
            el_id = p['element']
            p_data = players.get(el_id, {})
            p_name = safe_ascii(p_data.get('web_name', f"Player {el_id}"))
            t_short = team_shorts.get(p_data.get('team'), '')
            el_stats = live_stats.get(el_id, {}).get('stats', {})
            el_pts = el_stats.get('total_points', 0)
            mult = p.get('multiplier', 1)
            tot = el_pts * mult

            if p.get('is_captain'):
                cap_str = f"{p_name} ({el_pts} x {mult} = {tot}p)"
            if p.get('is_vice_captain'):
                vice_str = f"{p_name} ({el_pts}p)"

            if mult > 0:
                starters.append((p_name, tot, el_pts, t_short, el_stats.get('minutes', 0)))
            else:
                bench.append((p_name, el_pts, t_short))

        starters.sort(key=lambda x: x[1], reverse=True)
        bench.sort(key=lambda x: x[1], reverse=True)

        eligible = is_member_eligible_for_prize(m, gw12)
        gw11_r = gw11_results.get(m.id)
        gw11_pts = gw11_r.net_points if gw11_r else 0
        gw11_rank = gw11_r.league_rank if gw11_r else 0
        pts_diff = net - gw11_pts

        manager_summaries.append({
            'gw_rank': r.league_rank,
            'last_rank': gw11_rank,
            'name': safe_ascii(m.manager_name),
            'team': safe_ascii(m.team_name),
            'net': net,
            'gross': pts,
            'hits': hits,
            'chip': chip,
            'transfers_count': transfers_count,
            'transfers': tr_strs,
            'cap': cap_str,
            'vice': vice_str,
            'bench_pts': bench_pts,
            'starters': starters,
            'bench': bench,
            'eligible': eligible,
            'prize': r.gw_prize_won,
            'overall_rank': r.overall_rank,
            'total_overall_pts': m.total_overall_points,
            'gw11_pts': gw11_pts,
            'pts_diff': pts_diff,
        })

    manager_summaries.sort(key=lambda x: (x['gw_rank'], -x['net'], -x['gross']))

    for ms in manager_summaries:
        elig_str = "[PAID / ELIGIBLE]" if ms['eligible'] else "[FLAGGED / INELIGIBLE]"
        mv = ms['last_rank'] - ms['gw_rank']
        mv_str = f"+{mv}" if mv > 0 else (f"{mv}" if mv < 0 else "0")
        print(
            f"GW12 Pos {ms['gw_rank']} (Prev {ms['last_rank']}, Mv {mv_str}): {ms['name']} ({ms['team']}) | "
            f"Net: {ms['net']} (Gross: {ms['gross']}, Hit: -{ms['hits']}, GW11->{ms['gw11_pts']}, Diff:{ms['pts_diff']:+d}) | "
            f"Prize: Ksh. {ms['prize']} | OverallRank: #{ms['overall_rank']:,} | TotalPts: {ms['total_overall_pts']} {elig_str}"
        )
        print(f"   Chip: {ms['chip']} | Transfers ({ms['transfers_count']}): {'; '.join(ms['transfers']) or 'None'}")
        print(f"   Captain: {ms['cap']} | Vice: {ms['vice']}")
        print(f"   Bench ({ms['bench_pts']} pts): {', '.join([f'{b[0]} ({b[2]}:{b[1]}p)' for b in ms['bench']])}")
        print(f"   All Starters: {', '.join([f'{s[0]} ({s[3]}:{s[1]}p)' for s in ms['starters']])}")
        print("-" * 100)

    # 5. Also print Season Standings after GW12
    print("\n=================== OVERALL SEASON LEAGUE TABLE AFTER GW 12 ===================")
    all_members = list(Member.objects.filter(is_active=True))
    all_members.sort(key=lambda m: m.total_overall_points, reverse=True)
    for idx, m in enumerate(all_members, 1):
        print(f"  #{idx}. {safe_ascii(m.manager_name)} ({safe_ascii(m.team_name)}): {m.total_overall_points} total pts | Total Prizes: Ksh. {m.total_prizes_won}")


if __name__ == '__main__':
    inspect_gw12()
