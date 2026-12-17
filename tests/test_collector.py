import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/'output/TA-solarwinds-orion'
sys.path[:0]=[str(APP/'bin'),str(APP/'lib')]
import solarwinds_collector as c

class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.cp=c.Checkpoint(self.tmp.name,'solarwinds_alerts://test')
        self.item={'initial_start_time':'2026-01-01T00:00:00.000','index':'test'}
        self.writer=Mock()
    def tearDown(self): self.tmp.cleanup()
    def row(self,i,time='2026-01-01T00:00:01.000'):
        return {'EventID':i,'EventTime':time}
    def run_events(self,rows):
        with patch.object(c,'request_rows',side_effect=rows),patch.object(c,'PAGE_SIZE',2):
            c.run_input(Mock(),'https://host',True,self.item,'solarwinds_alerts://test','solarwinds_alerts',self.writer,self.cp)
    def test_same_time_pages(self):
        with patch.object(c,'request_rows',side_effect=[[self.row(1),self.row(2)],[self.row(3)]]) as request,patch.object(c,'PAGE_SIZE',2):
            c.run_input(Mock(),'https://host',True,self.item,'alerts','solarwinds_alerts',self.writer,self.cp)
        self.assertEqual(self.writer.write_event.call_count,3)
        self.assertEqual(request.call_args_list[1].args[3]['event_id'],2)
        self.assertEqual(self.cp.get()['id'],3)
    def test_write_failure_does_not_advance(self):
        self.writer.write_event.side_effect=IOError('write failed')
        with self.assertRaises(IOError): self.run_events([[self.row(1)]])
        self.assertIsNone(self.cp.get())
    def test_request_failure_keeps_completed_page(self):
        with self.assertRaises(TimeoutError): self.run_events([[self.row(1),self.row(2)],TimeoutError()])
        self.assertEqual(self.cp.get()['id'],2)
    def test_empty_response_keeps_cursor(self):
        self.cp.save({'time':'2026-01-01T00:00:01.000','id':2})
        self.run_events([[]]); self.assertEqual(self.cp.get()['id'],2)
    def test_unordered_rejected_before_write(self):
        with self.assertRaises(ValueError): self.run_events([[self.row(2),self.row(1)]])
        self.writer.write_event.assert_not_called()
        self.assertIsNone(self.cp.get())
    def test_fractional_precision(self):
        self.cp.save({'time':'2026-01-01T00:00:01.0','id':2})
        self.run_events([[self.row(3,'2026-01-01T00:00:01.001')]])
        self.assertEqual(self.cp.get()['id'],3)
    def test_seven_digit_precision(self):
        self.cp.save({"time":"2026-01-01T00:00:01.0000001","id":9})
        self.run_events([[self.row(1,"2026-01-01T00:00:01.0000002")]])
        self.assertEqual(self.cp.get()["id"],1)
    def test_invalid_timestamp(self):
        for value in ["2026-01-01'; DROP",'2026-02-30T00:00:00','2026-01-01T00:00:00+10:00']:
            with self.assertRaises(ValueError): c.timestamp(value)
    def test_request_transport(self):
        session=Mock(); response=session.post.return_value
        response.status_code=200; response.json.return_value={'results':[{'NodeID':1}]}
        self.assertEqual(c.request_rows(session,'https://host','SELECT',{'id':1}),[{'NodeID':1}])
        self.assertEqual(session.post.call_args.kwargs['timeout'],(10,60))
        self.assertFalse(session.post.call_args.kwargs['allow_redirects'])
        self.assertTrue(session.post.call_args.kwargs['verify'])
        response.close.assert_called_once()
    def test_http_errors_do_not_expose_body(self):
        session=Mock(); session.post.return_value.status_code=401
        session.post.return_value.text='PASSWORD'
        with self.assertRaisesRegex(RuntimeError,'HTTP 401') as caught: c.request_rows(session,'https://host','SELECT')
        self.assertNotIn('PASSWORD',str(caught.exception))
    def test_inventory_paging(self):
        with patch.object(c,'request_rows',side_effect=[[{'NodeID':1},{'NodeID':2}],[{'NodeID':3}]]) as request,patch.object(c,'PAGE_SIZE',2):
            c.run_input(Mock(),'https://host',True,{},'nodes','solarwinds_node_inventory',self.writer,self.cp)
        self.assertEqual(request.call_args_list[1].args[3],{'node_id':2})
        self.assertEqual(self.writer.write_event.call_count,3)
        self.assertNotIn('RWCommunity',request.call_args.args[2])
    def test_query_not_rewritten(self):
        with patch.object(c,'request_rows',return_value=[{'n':5}]) as request:
            c.run_input(Mock(),'https://host',True,{'query':'SELECT COUNT(*) AS n FROM Orion.Nodes'},'query','solarwinds_query',self.writer,self.cp)
        self.assertEqual(request.call_args.args[2],'SELECT COUNT(*) AS n FROM Orion.Nodes')
    def test_endpoints(self):
        self.assertIn('[::1]:17774',c.endpoint({'server':'::1'}))
        for host in ['https://host/path','host@evil','host/abc','']:
            with self.assertRaises(ValueError): c.endpoint({'server':host})
    def test_generated_routes(self):
        import configparser
        cfg=configparser.ConfigParser(); cfg.read(APP/'default/restmap.conf')
        for name in ['ta_solarwinds_orion_account','ta_solarwinds_orion_settings','ta_solarwinds_orion_solarwinds_query','ta_solarwinds_orion_solarwinds_alerts','ta_solarwinds_orion_solarwinds_node_inventory']:
            section=cfg['admin_external:'+name]
            self.assertTrue((APP/'bin'/section['handlerfile']).exists())
            self.assertIn('3.13',section['python.required'])
        self.assertEqual(cfg['admin:ta_solarwinds_orion_configuration']['capability.get'],'admin_all_objects')
    def test_collect_uses_ucc_realm(self):
        inputs=Mock(); inputs.metadata={'session_key':'test','checkpoint_dir':self.tmp.name,'server_uri':'https://localhost:8089'}
        inputs.inputs={'solarwinds_query://test':{'global_account':'account','query':'SELECT'}}
        manager=Mock(); manager.get_conf.return_value.get.side_effect=lambda name: {'additional_parameters':{'server':'host'},'logging':{'loglevel':'INFO'},'account':{'username':'user','password':'secret'},'proxy':{}}[name]
        with patch.object(c.conf_manager,'ConfManager',return_value=manager) as factory,patch.object(c,'run_input') as run,patch.object(c.log,'Logs'):
            c.collect(inputs,self.writer,'solarwinds_query')
            self.assertIn('#TA-solarwinds-orion#configs/conf-ta_solarwinds_orion_account',factory.call_args_list[0].kwargs['realm'])
            self.assertTrue(run.called)
    def test_proxy_auth_encoding(self):
        session=Mock(); c.configure_proxy(session,{'proxy_enabled':'1','proxy_url':'host','proxy_port':'8080','proxy_type':'socks5','proxy_rdns':'1','proxy_username':'a@b','proxy_password':'a:b'})
        self.assertEqual(session.proxies['https'],'socks5h://a%40b:a%3Ab@host:8080')

if __name__=='__main__': unittest.main()
