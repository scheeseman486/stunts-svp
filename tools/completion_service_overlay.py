"""Bounded foreground-only service points; never modify recovered physics data."""
FILES=['stateply/stateply.c','stateply/stateply_contact.c','state.c']
CALL='''#ifdef STUNTS_COMPLETION_SERVICE
    stunts_completion_service();
#endif
'''
def overlay(name,text):
    if name not in FILES:return text
    declaration='#ifdef STUNTS_COMPLETION_SERVICE\nextern void stunts_completion_service(void);\n#endif\n'
    if name=='stateply/stateply.c':
        for needle in ['\tprepare_wheel_motion(carstate, simd, &motion, car_index);\n',
                       '\tresolve_wheel_contacts(carstate, &motion, car_index);\n',
                       '\t\tcheck_car_body_planes(carstate, simd, car_index);\n']:
            assert text.count(needle)==1,needle
            text=text.replace(needle,needle+CALL)
    elif name=='stateply/stateply_contact.c':
        needle='\t\tlook_up_wheel_surface(carstate, motion, i);\n'
        assert text.count(needle)==1
        text=text.replace(needle,CALL+needle)
    else:
        needle='\tupdate_player_route_penalty();\n'
        assert text.count(needle)==1
        text=text.replace(needle,CALL+needle+CALL)
    return declaration+text
def strip(text):
    return text.replace('#ifdef STUNTS_COMPLETION_SERVICE\nextern void stunts_completion_service(void);\n#endif\n','').replace(CALL,'')
