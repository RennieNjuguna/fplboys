import os
import sys
import django
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'fpl_boys.settings')
django.setup()

from league.services.fpl_client import FPLSyncService, HEADERS
from league.models import Member, GameweekResult, Gameweek


def safe_str(val):
    return str(val).encode('utf-8', 'replace').decode('utf-8')


def inspect_gw(gw_num, s, teams, team_shorts, players, ineligible_names):
    print("\n" + "=" * 100)
    print(f"======================== GAMEWEEK {gw_num} FULL OFFICIAL AUDIT ========================")
    print("=" * 100)

    fixtures_resp = requests.get(
        f'https://fantasy.premierleague.com/api/fixtures/?event={gw_num}',
        headers=HEADERS,
        timeout=15,
    ).json()
    print(f"\n--- OFFICIAL GW {gw_num} FIXTURES & SCORES ---")
    for f in fixtures_resp:
        h_name = teams.get(f['team_h'], f"Team {f['team_h']}")
        a_name = teams.get(f['team_a'], f"Team {f['team_a']}")
        h_score = f.get('team_h_score')
        a_score = f.get('team_a_score')
        print(f"  {h_name} {h_score} - {a_score} {a_name} (Finished: {f.get('finished')})")

    live_resp = s.fetch_event_live(gw_num)
    live_stats = {el['id']: el for el in live_resp.get('elements', [])}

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
        p_name = p_info.get('web_name', f"Player {el_id}")
        top_players.append((p_name, t_short, pts, goals, assists, cs, bonus, mins, ps))
        if mins > 0 and pts <= 0:
            disaster_players.append((p_name, t_short, pts, rc, og, pm, gc, mins))

    top_players.sort(key=lambda x: x[2], reverse=True)
    print(f"\n--- TOP 20 PLAYERS IN GW {gw_num} ---")
    for p in top_players[:20]:
        print(f"  {p[0]} ({p[1]}): {p[2]} pts | G:{p[3]} A:{p[4]} CS:{p[5]} B:{p[6]} PS:{p[8]} Min:{p[7]}")

    disaster_players.sort(key=lambda x: x[2])
    print(f"\n--- NOTABLE <=0 PTS PLAYERS IN GW {gw_num} ---")
    for d in disaster_players[:20]:
        print(f"  {d[0]} ({d[1]}): {d[2]} pts | RC:{d[3]} OG:{d[4]} PenMiss:{d[5]} GC:{d[6]} Min:{d[7]}")

    gw = Gameweek.objects.get(number=gw_num)
    prev_gw = Gameweek.objects.filter(number=gw_num - 1).first()
    prev_ranks = {
        r.member_id: r.league_rank
        for r in (GameweekResult.objects.filter(gameweek=prev_gw) if prev_gw else [])
    }
    prev_pts = {
        r.member_id: r.net_points
        for r in (GameweekResult.objects.filter(gameweek=prev_gw) if prev_gw else [])
    }

    res_list = list(
        GameweekResult.objects.filter(gameweek=gw)
        .select_related('member')
        .order_by('league_rank', '-net_points', '-gw_points', 'overall_rank')
    )

    print(f"\n--- GW {gw_num} SQUAD & MANAGER AUDIT ---")
    for r in res_list:
        m = r.member
        picks = s.fetch_entry_picks(m.fpl_entry_id, gw_num)
        hist = picks.get('entry_history', {})
        pts = hist.get('points', r.gw_points)
        hits = hist.get('event_transfers_cost', r.transfer_cost)
        net = pts - hits
        chip = picks.get('active_chip') or "None"
        transfers_count = hist.get('event_transfers', 0)
        bench_pts = hist.get('points_on_bench', 0)

        try:
            tr_resp = requests.get(
                f"https://fantasy.premierleague.com/api/entry/{m.fpl_entry_id}/transfers/",
                headers=HEADERS,
                timeout=15,
            ).json()
            gw_transfers = [t for t in tr_resp if t.get('event') == gw_num]
        except Exception:
            gw_transfers = []

        tr_strs = []
        for t in gw_transfers:
            p_in_id = t.get('element_in')
            p_out_id = t.get('element_out')
            p_in = players.get(p_in_id, {}).get('web_name', p_in_id)
            p_out = players.get(p_out_id, {}).get('web_name', p_out_id)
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
            p_name = p_data.get('web_name', f"Player {el_id}")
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

        is_flagged = any(fn in m.manager_name for fn in ineligible_names)
        elig_str = "[INELIGIBLE]" if is_flagged else "[ELIGIBLE]"
        pr = prev_ranks.get(m.id, 0)
        mv = (pr - r.league_rank) if pr else 0
        pp = prev_pts.get(m.id, 0)

        print(
            f"Pos {r.league_rank} (Prev {pr}, Mv {mv:+d}): {m.manager_name} ({m.team_name}) | "
            f"Net: {net} (Gross: {pts}, Hit: -{hits}, Diff:{net - pp:+d}) | "
            f"Rank: #{r.overall_rank:,} {elig_str}"
        )
        print(f"   Chip: {chip} | Transfers ({transfers_count}): {'; '.join(tr_strs) or 'None'}")
        print(f"   Captain: {cap_str} | Vice: {vice_str}")
        print(f"   Bench ({bench_pts} pts): {', '.join([f'{b[0]} ({b[2]}:{b[1]}p)' for b in bench])}")
        print(f"   Starters: {', '.join([f'{s[0]} ({s[3]}:{s[1]}p)' for s in starters])}")


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    s = FPLSyncService()
    bootstrap = s.fetch_bootstrap()
    teams = {t['id']: t['name'] for t in bootstrap['teams']}
    team_shorts = {t['id']: t['short_name'] for t in bootstrap['teams']}
    players = {p['id']: p for p in bootstrap['elements']}

    # Flagged per user screenshots:
    inspect_gw(13, s, teams, team_shorts, players, ['Dennis', 'Samuel', 'Erick', 'Chris'])
    inspect_gw(14, s, teams, team_shorts, players, ['Dennis', 'Erick', 'Samuel', 'Chris'])
    inspect_gw(15, s, teams, team_shorts, players, ['Benn', 'Erick', 'Chris', 'Dennis'])

    print("\n" + "=" * 100)
    print("=================== SEASON TABLE AFTER GW 15 ===================")
    all_members = list(Member.objects.filter(is_active=True))
    all_members.sort(key=lambda m: m.total_overall_points, reverse=True)
    for idx, m in enumerate(all_members, 1):
        print(f"  #{idx}. {m.manager_name} ({m.team_name}): {m.total_overall_points} total pts")


if __name__ == '__main__':
    main()
