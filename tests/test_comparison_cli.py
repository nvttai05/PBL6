from scripts.run_robonose import build_argv
import pytest


def test_wrapper_keeps_port_and_legacy_while_enabling_comparison_registry():
    args=build_argv({'mode':'hardware','interface':'web',
        'hardware':{'port':'COM99','serial_kind':'native-cdc'},'web':{'port':8123},
        'model':{'directory':'models/old','sample_roots':['data/hardware']},
        'comparison_models':{'enabled':True,'config':'configs/dev_comparison_models.json'}})
    assert args[args.index('--port')+1]=='COM99'
    assert args[args.index('--web-port')+1]=='8123'
    assert args[args.index('--model-dir')+1]=='models/old'
    assert args[args.index('--comparison-config')+1]=='configs/dev_comparison_models.json'


def test_registry_disabled_is_backward_compatible():
    args=build_argv({'mode':'demo','interface':'web','comparison_models':{'enabled':False}})
    assert '--comparison-config' not in args and '--demo' in args
    with pytest.raises(SystemExit):build_argv({'mode':'demo','interface':'web','comparison_models':{'enabled':True}})
