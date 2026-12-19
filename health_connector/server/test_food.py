import os
import tempfile
import unittest
from unittest import mock

import hub
import previews
import reads
from hub import HealthError


class FakeHub:
    def __init__(self):
        self.food = [{'id': 'a1', 'name': 'Standard breakfast', 'at': '07:30', 'cal': 584, 'source': 'claude',
                      'plants': [{'name': 'cabbage', 'kind': 'plant'}], 'processing': {'label': 'Low risk'},
                      'nutrients': {'iron': 3.2}, 'zoe_pending': True}]
        self.posts = []
        self.cut = {'kcal': 2442.0, 'protein': 199.0, 'carbs': 227.0, 'fat': 81.0, 'fibre': 30.0}

    def get(self, path, **query):
        if path == '/food':
            return {'items': list(self.food), 'totals': {'cal': 584}, 'nutrient_totals': {'fibre': 3.1},
                    'targets': {'cal': 2000}, 'zoe': {'score': 50, 'fibre': 3.1, 'extra': 1}, 'timing': {'first': '07:30'}}
        if path == '/weight/daily':
            return {'rows': [], 'query': query}
        if path == '/cut':
            return {'date': '2026-12-19', 'settings': {'goal_weight': 100.0, 'start_date': '2026-11-26', 'start_weight': 110.9,
                                                       'rate_pct_wk': 1.0},
                    'weight': {'trend': 107.44, 'scale': 106.85, 'scale_date': '2026-12-18', 'week_change_kg': -0.6,
                               'eta': '2027-03-10', 'planned_end': '2027-01-30', 'to_go': 7.4, 'points': [1] * 50},
                    'waist': {'latest': {'t': '2026-12-06', 'v': 103.0}, 'goal': 86.0, 'due': True, 'points': []}}
        if path == '/weight/weekly':
            return {'weeks': [{'week_start': '2026-12-14', 'avg_kg': 106.8, 'weigh_ins': 4}]}
        if path == '/foods/saved':
            foods = [{'name': 'Standard breakfast', 'basis': 'serving', 'cal': 584}]
            return {'foods': [f for f in foods if not query.get('q') or query['q'].lower() in f['name'].lower()]}
        if path == '/targets':
            return {'food': {'daily_macros': {'cal': self.cut['kcal'], 'protein': self.cut['protein']}},
                    'weight_loss': dict(self.cut)}
        raise AssertionError(path)

    def post(self, path, body):
        self.posts.append((path, body))
        if path == '/food/enrich':
            return {'items': [{**i, 'plants': i.get('plants', [{'name': 'tomato', 'kind': 'plant'}]),
                               'processing': {'level': 'low', 'label': 'Low risk'}} for i in body['items']]}
        if path == '/food/items':
            if any(i.get('entry') == body['entry_id'] for i in self.food):
                return {'already_applied': True, 'totals': {}}
            self.food += [{**i, 'entry': body['entry_id'], 'at': body['at']} for i in body['items']]
            return {'totals': {'cal': 700}, 'nutrient_totals': {'fibre': 9}, 'zoe': {'score': 60}}
        if path == '/food/replace':
            if any(i.get('entry') == body['entry_id'] for i in self.food):
                return {'already_applied': True, 'totals': {}}
            n = next(k for k, i in enumerate(self.food) if i['id'] == body['id'])
            self.food[n:n + 1] = [{**i, 'id': f'r{k}', 'entry': body['entry_id']} for k, i in enumerate(body['items'])]
            return {'totals': {'cal': sum(i.get('cal', 0) for i in self.food)}}
        if path == '/food/remove':
            self.food = [i for i in self.food if i['id'] != body['id']]
            return {'totals': {'cal': sum(i.get('cal', 0) for i in self.food)}}
        if path == '/foods/saved/portion':
            return {'items': [{'name': f"{i['name']} ({i['amount']} {i['unit']})", 'cal': 584 * i['amount'], 'protein': 44,
                               'nutrients': {'iron': 4.0}} for i in body['items']]}
        if path == '/foods/saved':
            if body.get('foods'):
                return {'added': [f['name'] for f in body['foods']], 'replaced': [], 'count': 9}
            return {'removed': body['food']}
        if path == '/cut/waist':
            return {'waist': {'latest': {'t': body['date'], 'v': body['cm']}, 'goal': 86.0}}
        if path == '/cut/settings':
            self.cut.update(body['settings'])
            return {}
        raise AssertionError(path)


class FoodTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ['HEALTH_RUNTIME'] = self.tmp.name
        self.hub = FakeHub()
        self.patches = [mock.patch.object(hub, 'get', self.hub.get), mock.patch.object(hub, 'post', self.hub.post)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def salsa(self, **kw):
        return {'name': 'Salsa (30 g)', 'cal': 10, 'protein': 0.4, 'carbs': 2, 'fat': 0, 'fibre': 0.6,
                'nutrients': {'sodium': 120, 'vitaminC': 3}, 'notes': 'USDA generic, amount guessed', **kw}

    def test_preview_then_apply_keeps_claudes_numbers_once(self):
        p = previews.preview_food([self.salsa()], 'lunch', '2026-12-18', '12:10')
        self.assertEqual(p['possible_duplicates'], [])
        self.assertEqual((p['items'][0]['cal'], p['items'][0]['micros_given'], p['items'][0]['plants']), (10, 2, ['tomato']))
        sent = self.hub.posts[0][1]['items'][0]
        self.assertEqual((sent['source'], sent['notes']), ('claude', 'USDA generic, amount guessed'))
        a = previews.apply(p['preview_id'], 'req-food-0001')
        self.assertEqual((a['status'], a['day_fibre']), ('applied', 9))
        again = previews.apply(p['preview_id'], 'req-food-0001')
        self.assertEqual(again['status'], 'already_applied')
        self.assertEqual(sum(1 for i in self.hub.food if i['name'] == 'Salsa (30 g)'), 1)
        self.assertEqual(self.hub.food[-1]['at'], '12:10')

    def test_same_food_within_15_minutes_is_flagged(self):
        p = previews.preview_food([self.salsa(name='standard  BREAKFAST')], 'breakfast', '2026-12-18', '07:40')
        self.assertEqual([d['id'] for d in p['possible_duplicates']], ['a1'])
        self.assertIn('duplicate', p['message'])
        far = previews.preview_food([self.salsa(name='Standard breakfast')], 'breakfast', '2026-12-18', '08:00')
        self.assertEqual(far['possible_duplicates'], [])

    def test_given_plants_are_kept_and_strings_become_plants(self):
        previews.preview_food([self.salsa(plants=['tomato', 'onion'], fermented=0)], 'lunch', '2026-12-18', '12:00')
        sent = self.hub.posts[0][1]['items'][0]
        self.assertEqual(sent['plants'], [{'name': 'tomato', 'kind': 'plant'}, {'name': 'onion', 'kind': 'plant'}])

    def test_bad_input(self):
        with self.assertRaises(HealthError):
            previews.preview_food([self.salsa()], 'brunch', '2026-12-18', '12:00')
        with self.assertRaises(HealthError):
            previews.preview_food([self.salsa()], 'lunch', '2026-12-18', '25:00')
        with self.assertRaises(HealthError):
            previews.preview_food([{'name': ' ', 'cal': 1}], 'lunch', '2026-12-18', '12:00')
        with self.assertRaises(HealthError):
            previews.preview_food([], 'lunch', '2026-12-18', '12:00')

    def test_edit_replaces_one_food_once(self):
        p = previews.preview_edit_food('2026-12-18', 'a1', [self.salsa(name='Eggs, 2 large', cal=143)])
        self.assertEqual((p['replaces']['name'], p['day_kcal_before'], p['day_kcal_after']), ('Standard breakfast', 584, 143))
        self.assertEqual(self.hub.food[0]['name'], 'Standard breakfast')     # preview changes nothing
        r = previews.apply(p['preview_id'], 'edit-breakfast-1')
        self.assertEqual((r['status'], self.hub.food[0]['name'], self.hub.food[0]['source']), ('applied', 'Eggs, 2 large', 'claude'))
        self.assertEqual(previews.apply(p['preview_id'], 'edit-breakfast-1')['status'], 'already_applied')
        self.assertEqual(len(self.hub.food), 1)
        with self.assertRaises(HealthError):
            previews.preview_edit_food('2026-12-18', 'zzzz', [self.salsa()])

    def test_delete_removes_once(self):
        p = previews.preview_delete_food('2026-12-18', 'a1')
        self.assertEqual((p['removes']['name'], p['day_kcal_after']), ('Standard breakfast', 0))
        self.assertEqual(len(self.hub.food), 1)
        self.assertEqual(previews.apply(p['preview_id'], 'delete-bfast')['status'], 'applied')
        self.assertEqual(self.hub.food, [])
        self.assertEqual(previews.apply(p['preview_id'], 'delete-bfast')['status'], 'already_applied')

    def test_log_saved_food_goes_through_the_food_preview(self):
        p = previews.preview_log_saved([{'name': 'breakfast', 'amount': 1, 'unit': 'serving'}], 'breakfast', '2026-12-19', '08:00')
        self.assertEqual((p['items'][0]['cal'], p['items'][0]['micros_given']), (584, 1))
        r = previews.apply(p['preview_id'], 'saved-bfast-1')
        self.assertEqual(r['status'], 'applied')
        self.assertEqual(self.hub.food[-1]['source'], 'claude')

    def test_save_replace_remove_and_waist(self):
        p = previews.preview_save_food([{'name': 'Standard breakfast', 'basis': 'serving', 'cal': 590},
                                        {'name': 'Kumara', 'cal': 86}])
        self.assertEqual([(c['action'], c['was_cal']) for c in p['changes']], [('replace', 584), ('add', None)])
        self.assertEqual(previews.apply(p['preview_id'], 'save-food-1')['added'], ['Standard breakfast', 'Kumara'])
        r = previews.apply(previews.preview_save_food([{'name': 'standard breakfast'}], remove=True)['preview_id'], 'rm-food-1')
        self.assertEqual(r['removed'], ['standard breakfast'])
        with self.assertRaises(HealthError):
            previews.preview_save_food([{'name': 'Nothing like it'}], remove=True)
        w = previews.preview_log_waist(101.5, '2026-12-19')
        self.assertEqual(w['previous']['v'], 103.0)
        self.assertEqual(previews.apply(w['preview_id'], 'waist-1912')['latest'], {'t': '2026-12-19', 'v': 101.5})

    def test_weight_progress_is_trimmed(self):
        r = reads.weight_progress()
        self.assertEqual((r['trend_kg'], r['goal_date_at_current_pace'], r['weekly_averages'][0]['avg_kg']), (107.44, '2027-03-10', 106.8))
        self.assertNotIn('points', str(r.keys()))

    def test_set_calorie_target_only(self):
        p = previews.preview_targets({'kcal': 2000, 'protein': None})
        self.assertEqual(p['changes'], {'kcal': {'from': 2442.0, 'to': 2000.0}})
        self.assertEqual(p['unchanged']['protein'], 199.0)
        self.assertEqual(self.hub.cut['kcal'], 2442.0)          # nothing saved by the preview
        r = previews.apply(p['preview_id'], 'targets-2000')
        self.assertEqual(self.hub.posts[-1], ('/cut/settings', {'settings': {'kcal': 2000.0}}))
        self.assertEqual((r['daily_macros']['cal'], r['weight_loss']['protein']), (2000.0, 199.0))
        with self.assertRaises(HealthError):
            previews.preview_targets({'sugar': 10})

    def test_food_log_read_is_trimmed(self):
        r = reads.food_log('2026-12-18')
        [i] = r['items']
        self.assertEqual((i['plants'], i['processing'], i['nutrients']), (['cabbage'], 'Low risk', {'iron': 3.2}))
        self.assertNotIn('zoe_pending', i)
        self.assertNotIn('extra', r['zoe'])
        self.assertEqual(r['nutrient_totals'], {'fibre': 3.1})

    def test_weight_passes_dates(self):
        self.assertEqual(reads.weight('2026-12-01', '2026-12-18')['query'], {'start': '2026-12-01', 'end': '2026-12-18'})

    def test_paths_are_allowed(self):
        self.assertIn('/food', hub.READ_PATHS)
        self.assertIn('/weight/daily', hub.READ_PATHS)
        self.assertIn('/food/enrich', hub.WRITE_PATHS)


class ToolTests(unittest.TestCase):
    def test_tools_registered(self):
        import asyncio
        import cloud
        import server
        names = {t.name for t in asyncio.run(server.mcp.list_tools())}
        self.assertTrue({'health_preview_log_food', 'health_food_log', 'health_weight', 'health_preview_set_targets', 'health_preview_edit_food', 'health_preview_delete_food', 'health_saved_foods', 'health_preview_log_saved_food', 'health_preview_save_food', 'health_weight_progress', 'health_preview_log_waist'} <= names)
        cloud_names = {t.name for t in asyncio.run(cloud.mcp.list_tools())}
        self.assertEqual(cloud_names, {'health_daily', 'health_weight', 'health_food_log', 'health_weight_progress'})
        for t in asyncio.run(cloud.mcp.list_tools()):
            self.assertTrue(t.annotations.readOnlyHint)


if __name__ == '__main__':
    unittest.main()
