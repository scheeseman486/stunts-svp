"""Original DOS menu regions and minimal H40 border-safe layout adjustments."""
MAIN_DOS_BUTTONS=[('Drive',(105,208,119,197)),('Car',(66,107,77,120)),('Opponent',(5,67,114,170)),('Track',(190,253,76,122)),('Options',(255,312,116,166))]
CAR_DOS_BUTTONS=[('Done',(229,316,107,124)),('Next',(229,316,125,142)),('Last',(229,316,143,160)),('Auto',(229,316,161,178)),('Color',(229,316,179,196))]
def result_buttons(form=0):
 if form==0:return [dict(label='Continue',left=128,right=199,top=186,bottom=209)]
 labels=['View Replay','Drive','Main Menu']if form==2 else['View High','View Replay','Race','Main Menu'];left=48 if form==2 else 4
 return [dict(label=label,left=left+80*i,right=left+71+80*i,top=186,bottom=209)for i,label in enumerate(labels)]
def track_preview_buttons():
 labels=('More Tracks','New/Edit Tracks','Main Menu')
 return [dict(label=label,left=17+96*i,right=111+96*i,top=184,bottom=208)
         for i,label in enumerate(labels)]
def display_buttons(menu_id):
 if menu_id=='results':return result_buttons()
 if menu_id=='track-preview':return track_preview_buttons()
 if menu_id=='opponent-selection':
  return [dict(label=label,left=21+56*i,right=75+56*i,top=190,bottom=208)
          for i,label in enumerate(['Prev','Next','Time Trial','Car','Done'])]
 # CAR_DOS_BUTTONS are inclusive hit regions. The baked VGA button artwork
 # begins one pixel inside their origin; selector bounds follow that frame.
 result=[]
 for label,(l,r,t,b)in CAR_DOS_BUTTONS if menu_id=='car-selection'else MAIN_DOS_BUTTONS:
  if menu_id=='car-selection':result.append(dict(label=label,left=l+1,right=r+1,top=t+13,bottom=b+13))
  else:result.append(dict(label=label,left=max(8,l),right=min(312,r),top=max(8,t)+12,bottom=min(192,b)+12))
 return result
