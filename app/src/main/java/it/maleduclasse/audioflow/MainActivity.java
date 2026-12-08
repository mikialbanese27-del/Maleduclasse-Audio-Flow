package it.maleduclasse.audioflow;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.media.MediaPlayer;
import android.media.MediaRecorder;
import android.os.*;
import android.speech.RecognizerIntent;
import android.text.*;
import android.text.style.ForegroundColorSpan;
import android.view.*;
import android.view.inputmethod.InputMethodManager;
import android.widget.*;
import org.json.*;
import java.io.*;
import java.util.*;
import java.nio.charset.StandardCharsets;

/** Full mobile-first editor: Projects, Script, Cast, Dubbing; timeline/sound library live on PC. */
public final class MainActivity extends Activity {
  private static final int MIC=101,IMPORT_WORD=102,IMPORT_TAKE=103,DICTATE=104,IMPORT_EPISODE=105,IMPORT_AVATAR=106,IMPORT_SCRIPT=107,EXPORT_SCRIPT=108,IMPORT_CAST=109,EXPORT_CAST=110,IMPORT_BACKUP=111,EXPORT_BACKUP=112;
  private String avatarTarget="",importTakeTargetLine="",dubbingSearch="";
  private final int BG=Color.rgb(20,18,29),PANEL=Color.rgb(36,31,48),TEXT=Color.rgb(244,241,248);
  private final int PURPLE=Color.rgb(168,112,255),YELLOW=Color.rgb(201,255,87),GREEN=Color.rgb(27,118,78),RED=Color.rgb(170,52,77),BROWN=Color.rgb(110,80,140);
  private MobileStore store;private MobileSync sync;
  private JSONObject active;private JSONObject cast;
  private String page="Progetti",selectedLine="",actorFilter="Tutti",lastSync="Non sincronizzato";
  private String filterMode="Doppiatore";private boolean pcOnline=false;private TextView connectionDot;
  private boolean recordingPending=false;private AlertDialog reviewDialog;
  private ArrayList<Integer> capturedPeaks=new ArrayList<>();private final Runnable sampleAmplitude=new Runnable(){
    @Override public void run(){if(recorder==null)return;
      try{capturedPeaks.add(Math.max(2,recorder.getMaxAmplitude()));}catch(Exception ignored){}
      ui.postDelayed(this,110);
    }
  };
  private LinearLayout root,body;private EditText editor;private String draft="";private boolean editorDirty=false,styling=false;
  private Handler ui=new Handler(Looper.getMainLooper());private Runnable stylingJob;private PopupWindow suggestions;
  private MediaRecorder recorder;private MediaPlayer player;private File recordingFile;private String recordingLine="";private boolean recordingProvisional=false;private boolean syncBusy=false;
  private AlertDialog takeDialog;private Chronometer recordingClock;private long lastAutoSync=0L;
  private Button recorderButton;private String selectedTakeName="";
  private boolean pendingPreferred=false;
  private Runnable deckSeekTick;
  private android.widget.SeekBar deckSeekBar;
  private android.widget.TextView deckTimeLabel;
  private long deckRecordStartMs=0L,deckLastDurationMs=0L;
  private File deckAudioFile;
  // The scrolling dubbing deck keeps a distinct selected take per dialogue line.
  private final java.util.Map<String,String> deckTakeSelection=new java.util.HashMap<>();
  private final java.util.Map<String,Button> deckRecordButtons=new java.util.LinkedHashMap<>();
  private final java.util.Map<String,File> deckCurrentAudio=new java.util.HashMap<>();
  private final java.util.Map<String,Chronometer> deckTimers=new java.util.HashMap<>();
  private ScrollView deckScroller;
  private String deckCharacterKey="";
  // Pressing + only arms the next take. REC explicitly starts microphone capture.
  private final java.util.Set<String> deckArmedLines=new java.util.HashSet<>();


  private Button activePlayButton;private File activePlayFile;
  private Button dictationButton;private android.speech.SpeechRecognizer speechRecognizer;
  private boolean dictationActive=false;

  @Override public void onCreate(Bundle state){super.onCreate(state);getWindow().setStatusBarColor(BG);getWindow().setNavigationBarColor(BG);
    // Own the system-bar insets rather than rendering behind clock / navigation buttons.
    getWindow().getDecorView().setSystemUiVisibility(0);
    getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
    store=new MobileStore(this);sync=new MobileSync(this,store);cast=store.cast();
    String pid=getPreferences(0).getString("current_project","");active=store.project(pid);
    if(MobileStore.str(active,"project_id").isEmpty()){List<JSONObject> ps=store.projects();active=ps.isEmpty()?null:ps.get(0);}
    show();
  }
  private final Runnable lanHeartbeat=new Runnable(){
    @Override public void run(){autoSync();ui.postDelayed(this,12000);}
  };
  @Override protected void onResume(){super.onResume();ui.removeCallbacks(lanHeartbeat);ui.postDelayed(lanHeartbeat,1100);}
  @Override protected void onPause(){ui.removeCallbacks(lanHeartbeat);stopDictation();super.onPause();}
  private boolean wifiConnected(){
    ConnectivityManager cm=(ConnectivityManager)getSystemService(CONNECTIVITY_SERVICE);
    if(cm==null)return false;Network network=cm.getActiveNetwork();if(network==null)return false;
    NetworkCapabilities cap=cm.getNetworkCapabilities(network);
    return cap!=null&&cap.hasTransport(NetworkCapabilities.TRANSPORT_WIFI);
  }
  private void autoSync(){
    long now=SystemClock.elapsedRealtime();
    if(!wifiConnected()){pcOnline=false;updateConnectionDot();return;}
    if(page.equals("⚙ Cast")||(editor!=null&&editor.hasFocus())||sync==null||sync.url().isEmpty()||syncBusy||recorder!=null||recordingPending||editorDirty||
       (lastAutoSync>0&&now-lastAutoSync<11000))return;
    lastAutoSync=now;syncBusy=true;
    background(()->{
      try{
        sync.reconnect();
        MobileSync.Result result=sync.synchronizeAll();
        runOnUiThread(()->{
          syncBusy=false;pcOnline=true;updateConnectionDot();lastSync="Automatico: "+result.message();
          if(result.receivedProjects>0||result.receivedTakes>0||result.avatars>0){
            cast=store.cast();
            if(active!=null)active=store.project(pid());
            if(page.equals("Progetti")||page.equals("⚙ Cast")||
               (page.equals("Doppiaggio")&&(takeDialog==null||!takeDialog.isShowing())))show();
            else if(page.equals("Sceneggiatura")&&editor!=null&&!editorDirty&&!editor.hasFocus()){
              editor.setText(MobileStore.str(active,"script"));applySyntax();
            }
          }else if(page.equals("Sincronizza"))show();
        });
      }catch(Exception ex){
        runOnUiThread(()->{syncBusy=false;pcOnline=false;updateConnectionDot();lastSync="PC non raggiungibile o conflitto: "+ex.getMessage();});
      }
    });
  }
  private int dp(int n){return Math.round(n*getResources().getDisplayMetrics().density);}
  private LinearLayout column(){LinearLayout l=new LinearLayout(this);l.setOrientation(LinearLayout.VERTICAL);return l;}
  private LinearLayout row(){LinearLayout l=new LinearLayout(this);l.setOrientation(LinearLayout.HORIZONTAL);l.setGravity(Gravity.CENTER_VERTICAL);return l;}
  private GradientDrawable box(int color,int radius,int strokeColor,int strokeWidth){GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(radius));if(strokeWidth>0)d.setStroke(dp(strokeWidth),strokeColor);return d;}
  private TextView label(String s,int size,int color,boolean bold){TextView v=new TextView(this);v.setText(s);v.setTextColor(color);v.setTextSize(size);v.setPadding(dp(7),dp(7),dp(7),dp(7));if(bold)v.setTypeface(Typeface.DEFAULT,Typeface.BOLD);return v;}
  private Button btn(String s,int color,Runnable handler){
    Button b=new Button(this);b.setText(s);b.setAllCaps(false);b.setTextSize(13);
    b.setPadding(dp(10),dp(5),dp(10),dp(5));
    int stroke=color==PANEL?Color.rgb(94,79,120):color;
    b.setTextColor(color==PANEL?TEXT:color);
    b.setMinHeight(0);b.setMinWidth(0);
    b.setBackgroundTintList(null);
    b.setBackground(box(Color.rgb(27,24,39),17,stroke,1));
    b.setOnClickListener(v->handler.run());return b;
  }
  private void addButton(LinearLayout target,String label,int color,Runnable handler){
    Button b=btn(label,color,handler);
    LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,dp(46));
    lp.setMargins(0,dp(5),0,dp(8));target.addView(b,lp);
  }
  private void pad(View v){v.setPadding(dp(12),dp(12),dp(12),dp(12));}
  private void section(String s,int color){TextView title=label(s,19,color,true);body.addView(title);}
  private void note(String s){body.addView(label(s,13,Color.rgb(179,173,193),false));}
  private void toast(String s){Toast.makeText(this,s,Toast.LENGTH_LONG).show();}
  private String pid(){return active==null?"":MobileStore.str(active,"project_id");}
  private void setProject(JSONObject p){active=p;selectedLine="";if(p!=null)getPreferences(0).edit().putString("current_project",pid()).apply();page="Sceneggiatura";show();}
  private void updateConnectionDot(){
    if(connectionDot!=null)connectionDot.setTextColor(pcOnline?Color.rgb(63,204,139):Color.rgb(235,84,102));
  }
  private void choiceSheet(String title,String[] choices,java.util.function.Consumer<Integer> onChoice){
    LinearLayout pane=column();pane.setPadding(dp(16),dp(13),dp(16),dp(17));
    pane.setBackground(box(Color.rgb(29,24,41),22,PURPLE,1));
    TextView heading=label(title,18,TEXT,true);pane.addView(heading);
    final AlertDialog dialog=new AlertDialog.Builder(this).setView(pane).create();
    for(int i=0;i<choices.length;i++){
      final int selected=i;
      Button option=btn(choices[i],i==0?YELLOW:PURPLE,()->{
        dialog.dismiss();onChoice.accept(selected);
      });
      option.setTextColor(TEXT);option.setTextSize(15);option.setGravity(Gravity.CENTER_VERTICAL|Gravity.START);
      LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,dp(49));
      lp.setMargins(0,dp(8),0,dp(2));pane.addView(option,lp);
    }
    dialog.show();dialog.getWindow().setBackgroundDrawableResource(android.R.color.transparent);
    dialog.getWindow().setLayout((int)(getResources().getDisplayMetrics().widthPixels*.91f),-2);
  }
  private void showSettingsMenu(View anchor){
    choiceSheet("Impostazioni",new String[]{"Cast e personaggi","Sincronizzazione Windows"},index->{
      openPage(index==0?"⚙ Cast":"Sincronizza");
    });
  }
  private Button iconButton(String glyph,int tint,Runnable handler){
    Button b=btn(glyph,tint,handler);b.setTextColor(tint);b.setTextSize(20);
    b.setPadding(0,0,0,0);b.setMinWidth(0);b.setMinHeight(0);
    return b;
  }
  private View navButton(String glyph,String title,String destination){
    boolean selected=page.equals(destination);
    LinearLayout tab=column();tab.setGravity(Gravity.CENTER);
    tab.setBackground(box(selected?YELLOW:Color.rgb(27,24,39),16,selected?YELLOW:Color.rgb(83,70,105),1));
    int ink=selected?Color.rgb(38,22,65):TEXT;
    int kind=destination.equals("Progetti")?0:destination.equals("Sceneggiatura")?1:2;
    NavGlyphView symbol=new NavGlyphView(this,kind,ink);
    tab.addView(symbol,new LinearLayout.LayoutParams(-1,dp(35)));
    TextView caption=label(title,12,ink,true);caption.setGravity(Gravity.CENTER);
    tab.addView(caption,new LinearLayout.LayoutParams(-1,dp(20)));
    tab.setContentDescription(title);tab.setOnClickListener(v->openPage(destination));
    return tab;
  }
  private void show(){
    stopDictation();dictationButton=null;dismissSuggestions();editor=null;editorDirty=false;
    root=column();root.setBackgroundColor(BG);setContentView(root);
    // Non-edge-to-edge window: system status/navigation bars reserve their own space.
    getWindow().getDecorView().setFitsSystemWindows(true);
    getWindow().setStatusBarColor(Color.rgb(18,15,29));
    getWindow().setNavigationBarColor(Color.rgb(18,15,29));
    LinearLayout header=row();header.setGravity(Gravity.CENTER_VERTICAL);
    header.setPadding(dp(8),dp(3),dp(10),dp(3));header.setBackgroundColor(Color.rgb(26,23,36));
    View brand=BrandLogo.view(this);
    brand.setContentDescription("Apri navigazione");
    brand.setOnClickListener(v->choiceSheet("Navigazione",new String[]{"▦  Progetti","✎  Scrivi","🎙  Doppiaggio"},index->{
      openPage(index==0?"Progetti":index==1?"Sceneggiatura":"Doppiaggio");
    }));
    header.addView(brand,new LinearLayout.LayoutParams(dp(49),dp(49)));
    TextView headerTitle=label(active==null?"Maleduclasse":MobileStore.str(active,"title"),
      15,TEXT,true);headerTitle.setGravity(Gravity.CENTER);headerTitle.setMaxLines(1);
    headerTitle.setEllipsize(android.text.TextUtils.TruncateAt.END);
    LinearLayout.LayoutParams ht=new LinearLayout.LayoutParams(0,dp(48),1);
    ht.setMargins(dp(3),0,dp(4),0);header.addView(headerTitle,ht);
    connectionDot=label("●",20,pcOnline?Color.rgb(63,204,139):Color.rgb(235,84,102),true);
    connectionDot.setContentDescription(pcOnline?"PC collegato":"PC non collegato");
    header.addView(connectionDot);
    ImageButton settings=new ImageButton(this);
    settings.setImageResource(R.drawable.settings_gear);
    settings.setColorFilter(TEXT);settings.setBackground(box(Color.rgb(29,24,41),14,PURPLE,1));
    settings.setContentDescription("Apri impostazioni");
    settings.setScaleType(android.widget.ImageView.ScaleType.CENTER_INSIDE);
    settings.setPadding(dp(10),dp(10),dp(10),dp(10));
    settings.setOnClickListener(v->showSettingsMenu(v));
    LinearLayout.LayoutParams settingsLp=new LinearLayout.LayoutParams(dp(44),dp(44));
    settingsLp.setMargins(dp(9),0,0,0);header.addView(settings,settingsLp);root.addView(header);
    if(page.equals("Sceneggiatura")&&active!=null)addScriptPresetToolbar();
    ScrollView scroll=new ScrollView(this);scroll.setFillViewport(false);
    scroll.setVerticalScrollBarEnabled(false);
    root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
    body=column();body.setPadding(dp(12),dp(6),dp(12),dp(20));scroll.addView(body);
    switch(page){case "Progetti":renderProjects();break;case "Sceneggiatura":renderScript();break;
      case "Doppiaggio":renderDubbing();break;case "⚙ Cast":renderCast();break;default:renderSync();}
  }
  private void openPage(String target){if(editor!=null&&editorDirty){new AlertDialog.Builder(this).setTitle("Sceneggiatura modificata").setMessage("Salvare il copione sul telefono prima di uscire?")
      .setPositiveButton("Salva",(d,w)->{if(saveEditor())go(target);}).setNeutralButton("Non salvare",(d,w)->go(target)).setNegativeButton("Resta qui",null).show();return;}go(target);}
  private void go(String target){page=target;show();}
  private void requireProject(Runnable action){if(active==null){toast("Crea prima un progetto");openPage("Progetti");}else action.run();}
  private void askText(String title,String original,java.util.function.Consumer<String> done){EditText field=new EditText(this);field.setTextColor(TEXT);field.setText(original);field.setSingleLine(true);field.setSelectAllOnFocus(true);field.setPadding(dp(18),dp(12),dp(18),dp(12));new AlertDialog.Builder(this).setTitle(title).setView(field).setPositiveButton("Salva",(d,w)->{String name=field.getText().toString().trim();if(name.isEmpty())toast("Nome obbligatorio");else done.accept(name);}).setNegativeButton("Annulla",null).show();}
  private void confirm(String title,String message,String action,Runnable run){new AlertDialog.Builder(this).setTitle(title).setMessage(message).setPositiveButton(action,(d,w)->run.run()).setNegativeButton("Annulla",null).show();}
  private LinearLayout card(int background){LinearLayout l=column();l.setBackground(box(background,12,Color.rgb(59,48,73),1));pad(l);LinearLayout.LayoutParams params=new LinearLayout.LayoutParams(-1,-2);params.setMargins(0,0,0,dp(9));body.addView(l,params);return l;}
  private LinearLayout actionRow(){LinearLayout l=row();l.setPadding(0,dp(3),0,dp(3));return l;}
  private void projectActions(View anchor,JSONObject p){
    String id=MobileStore.str(p,"project_id");
    choiceSheet(MobileStore.str(p,"title"),
      new String[]{"✎  Rinomina","▣  Duplica","▤  Archivia","✕  Elimina definitivamente"},choice->{
      switch(choice){
        case 0:askText("Rinomina episodio",MobileStore.str(p,"title"),name->{
          MobileStore.put(p,"title",name);MobileStore.put(p,"dirty",true);store.saveProject(p);show();
        });break;
        case 1:setProject(store.duplicateProject(p));break;
        case 2:confirm("Archivia episodio?","Nascondo l'episodio solo sul telefono.","Archivia",()->{
          store.trashProject(p);if(id.equals(pid()))active=null;show();
        });break;
        case 3:confirm("Elimina definitivamente?","Elimina il progetto e le registrazioni locali. Il PC rimane invariato.","Elimina",()->{
          store.deletePermanently(id);if(id.equals(pid()))active=null;show();
        });break;
      }
    });
  }
  private void renderProjects(){
    section("I tuoi episodi",TEXT);
    addButton(body,"＋ Nuovo episodio",PURPLE,()->askText("Titolo del nuovo episodio","",name->setProject(store.createProject(name))));
    for(JSONObject p:store.projects()){
      String id=MobileStore.str(p,"project_id");
      LinearLayout panel=card(Color.rgb(33,29,44));panel.setPadding(dp(16),dp(14),dp(12),dp(14));
      LinearLayout row=row();
      LinearLayout summary=column();
      summary.addView(label(MobileStore.str(p,"title"),18,TEXT,true));
      JSONArray lines=p.optJSONArray("lines");
      String status=p.optBoolean("dirty",false)?"Da sincronizzare":"Sul dispositivo";
      summary.addView(label((lines==null?0:lines.length())+" battute  ·  "+status,12,Color.rgb(168,162,181),false));
      row.addView(summary,new LinearLayout.LayoutParams(0,-2,1));
      Button more=btn("⋮",PANEL,()->{});more.setTextSize(23);
      more.setOnClickListener(v->projectActions(v,p));row.addView(more);
      panel.addView(row);panel.setOnClickListener(v->setProject(store.project(id)));
    }
    if(!store.archivedProjects().isEmpty()){
      body.addView(label("Archivio",16,Color.rgb(175,164,188),true));
      for(JSONObject p:store.archivedProjects()){
        String id=MobileStore.str(p,"project_id");
        LinearLayout cell=card(PANEL);LinearLayout horizontal=row();
        horizontal.addView(label(MobileStore.str(p,"title"),15,TEXT,true),new LinearLayout.LayoutParams(0,-2,1));
        Button more=btn("⋮",PANEL,()->{});more.setTextSize(22);
        more.setOnClickListener(v->{
          PopupMenu menu=new PopupMenu(this,v);
          menu.getMenu().add("Ripristina").setOnMenuItemClickListener(item->{store.restoreProject(p);show();return true;});
          menu.getMenu().add("Elimina definitivamente").setOnMenuItemClickListener(item->{
            confirm("Eliminare definitivamente?","Questo progetto e le take locali verranno rimossi.","Elimina",()->{store.deletePermanently(id);show();});
            return true;
          });menu.show();
        });horizontal.addView(more);cell.addView(horizontal);
      }
    }
  }
  private void renderScript(){if(active==null){section("Sceneggiatura",PURPLE);note("Apri o crea un progetto prima di scrivere il copione.");return;}
    editor=new EditText(this);editor.setTextColor(TEXT);editor.setHintTextColor(Color.GRAY);editor.setHint("/scena Scena 1\n@Personaggio\nScrivi qui la battuta...");editor.setTextSize(17);
    editor.setGravity(Gravity.TOP);editor.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_FLAG_MULTI_LINE|android.text.InputType.TYPE_TEXT_FLAG_CAP_SENTENCES|android.text.InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
    editor.setTypeface(Typeface.MONOSPACE);editor.setPadding(dp(14),dp(14),dp(14),dp(14));editor.setBackground(box(Color.rgb(25,31,49),10,PURPLE,1));editor.setMinLines(12);editor.setMinimumHeight(Math.max(dp(360),(int)(getResources().getDisplayMetrics().heightPixels*0.65)));
    draft=MobileStore.str(active,"script");editor.setText(draft);editor.setSelection(editor.length());body.addView(editor,new LinearLayout.LayoutParams(-1,-2));applySyntax();
    editor.addTextChangedListener(new TextWatcher(){public void beforeTextChanged(CharSequence s,int a,int count,int after){}public void onTextChanged(CharSequence s,int start,int before,int count){if(!styling)editorDirty=!s.toString().equals(MobileStore.str(active,"script"));}
      public void afterTextChanged(Editable e){if(styling)return;if(stylingJob!=null)ui.removeCallbacks(stylingJob);stylingJob=()->{applySyntax();characterSuggestions();};ui.postDelayed(stylingJob,190);}});
    LinearLayout saveRow=row();saveRow.setGravity(Gravity.CENTER);
    Button save=btn("✓ Salva sceneggiatura",PURPLE,()->{if(saveEditor())toast("Copione salvato");});
    saveRow.addView(save,new LinearLayout.LayoutParams(dp(220),dp(54)));
    LinearLayout.LayoutParams rowParams=new LinearLayout.LayoutParams(-1,-2);
    rowParams.setMargins(0,dp(14),0,dp(8));body.addView(saveRow,rowParams);
  }

  private void openScriptSearch() {
    if(editor==null)return;
    EditText target=editor;
    String snapshot=target.getText().toString();
    ScriptSearch index=new ScriptSearch(snapshot);
    LinearLayout fields=column();
    pad(fields);
    EditText query=new EditText(this);
    query.setSingleLine(true);
    query.setHint("Parole chiave");
    query.setImeOptions(android.view.inputmethod.EditorInfo.IME_ACTION_SEARCH);
    fields.addView(query);
    TextView count=label("Cerca una o più parole nella stessa riga.",13,TEXT,false);
    count.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
    fields.addView(count);
    ListView results=new ListView(this);
    fields.addView(results,new LinearLayout.LayoutParams(-1,Math.min(dp(290),getResources().getDisplayMetrics().heightPixels/3)));
    ArrayList<ScriptSearch.Match> matches=new ArrayList<>();
    ArrayAdapter<String> rows=new ArrayAdapter<>(this,android.R.layout.simple_list_item_1);
    results.setAdapter(rows);
    Runnable filter=()->{
      String text=query.getText().toString().trim();
      matches.clear();
      matches.addAll(index.find(text));
      rows.setNotifyOnChange(false);
      rows.clear();
      for(ScriptSearch.Match match:matches)rows.add("Riga "+match.row+" · "+match.snippet);
      rows.notifyDataSetChanged();
      count.setText(text.isEmpty()?"Cerca una o più parole nella stessa riga.":
          matches.isEmpty()?"Nessun risultato":matches.size()==1?"1 risultato":matches.size()+" risultati");
    };
    query.addTextChangedListener(new TextWatcher(){
      public void beforeTextChanged(CharSequence s,int start,int count,int after){}
      public void onTextChanged(CharSequence s,int start,int before,int count){filter.run();}
      public void afterTextChanged(Editable edit){}
    });
    AlertDialog dialog=new AlertDialog.Builder(this).setTitle("Cerca nel copione").setView(fields)
        .setNegativeButton("Chiudi",null).create();
    java.util.function.IntConsumer open=position->{
      if(editor!=target||!snapshot.contentEquals(target.getText())){
        dialog.dismiss();
        toast("Copione aggiornato. Riapri la ricerca.");
        return;
      }
      ScriptSearch.Match match=matches.get(position);
      dialog.dismiss();
      target.requestFocus();
      target.setSelection(match.start,match.end);
      target.post(()->{
        Layout layout=target.getLayout();
        if(layout==null)return;
        int line=layout.getLineForOffset(match.start);
        int top=target.getTotalPaddingTop()+layout.getLineTop(line);
        int bottom=target.getTotalPaddingTop()+layout.getLineBottom(line);
        target.requestRectangleOnScreen(new android.graphics.Rect(0,top,target.getWidth(),bottom),true);
      });
    };
    results.setOnItemClickListener((parent,view,position,id)->open.accept(position));
    query.setOnEditorActionListener((view,action,event)->{
      if(action!=android.view.inputmethod.EditorInfo.IME_ACTION_SEARCH||matches.isEmpty())return false;
      open.accept(0);
      return true;
    });
    dialog.show();
    query.requestFocus();
    dialog.getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_VISIBLE
        |WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
  }

  private LinearLayout makeScriptActionIcons(){
    LinearLayout scriptTop=row();scriptTop.setGravity(Gravity.CENTER_VERTICAL);

    Button mic=btn("🎙",PANEL,()->toggleDictation());
    mic.setBackgroundColor(Color.TRANSPARENT);mic.setTextColor(TEXT);mic.setTextSize(23);
    mic.setPadding(0,0,0,0);mic.setContentDescription("Dettatura");
    dictationButton=mic;
    LinearLayout.LayoutParams micLp=new LinearLayout.LayoutParams(dp(43),dp(43));
    micLp.setMargins(dp(5),0,dp(3),0);scriptTop.addView(mic,micLp);
    Button menuButton=btn("⋮",PANEL,()->{});
    menuButton.setTextSize(26);menuButton.setTextColor(TEXT);
    menuButton.setPadding(0,0,0,0);menuButton.setBackgroundColor(Color.TRANSPARENT);
    menuButton.setContentDescription("Altre azioni sceneggiatura");
    menuButton.setOnClickListener(v->choiceSheet("Strumenti sceneggiatura",
      new String[]{"Importa Word","Controllo tag del cast","Statistiche","Copia per WhatsApp","Importa TXT","Esporta TXT"},choice->{
        switch(choice){
          case 0:importWord();break;
          case 1:if(editor!=null)showValidation(editor.getText().toString());break;
          case 2:showStats();break;
          case 3:copyWhatsApp();break;
          case 4:openScriptDocument(false);break;
          case 5:openScriptDocument(true);break;
        }
      }));
    LinearLayout.LayoutParams menuLp=new LinearLayout.LayoutParams(dp(42),dp(43));
    menuLp.setMargins(dp(3),0,0,0);scriptTop.addView(menuButton,menuLp);
    return scriptTop;

  }
  private void addScriptPresetToolbar(){
    HorizontalScrollView scroll=new HorizontalScrollView(this);scroll.setHorizontalScrollBarEnabled(false);
    LinearLayout presets=row();
    Button search=btn("Cerca",PANEL,this::openScriptSearch);
    search.setTextSize(12);
    search.setContentDescription("Cerca nel copione");
    LinearLayout.LayoutParams searchParams=new LinearLayout.LayoutParams(-2,dp(36));
    searchParams.setMargins(dp(3),0,dp(7),0);
    presets.addView(search,searchParams);
    String[] names={"@ Personaggio","Scena","Azione","Pausa","SFX"};
    String[] tokens={"","/scena ","/ ","/pausa 1.5","/sfx "};
    int[] colors={GREEN,Color.rgb(55,104,169),RED,PANEL,Color.rgb(153,65,118)};
    for(int i=0;i<names.length;i++){
      final int which=i;
      Button b=btn(names[i],colors[i],()->{if(which==0)chooseCharacterInsert();else if(which==4)openSfxLibrary();else insertScriptToken(tokens[which]);});
      b.setFocusable(false);b.setTextSize(12);
      LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-2,dp(36));lp.setMargins(dp(3),0,dp(7),0);
      presets.addView(b,lp);
    }
    Button copy=btn("Copia WhatsApp",GREEN,this::copyWhatsApp);copy.setTextSize(12);copy.setFocusable(false);presets.addView(copy,new LinearLayout.LayoutParams(-2,dp(36)));
    scroll.addView(presets);root.addView(scroll);
    addCharacterShortcuts();
  }
  private void openSfxLibrary() {
    if(sync.url().isEmpty()){
      toast("Collega il PC per cercare nella libreria SFX");
      insertScriptToken("/sfx ");
      return;
    }
    background(()->{
      try {
        sync.reconnect();
        JSONArray sounds=sync.get("/api/sync/sfx").getJSONArray("sounds");
        runOnUiThread(()->{if(editor!=null)showSfxLibrary(sounds);});
      } catch(Exception ex){
        runOnUiThread(()->toast("Libreria SFX: "+ex.getMessage()));
      }
    });
  }
  private void showSfxLibrary(JSONArray sounds) {
    LinearLayout fields=column();
    pad(fields);
    EditText query=new EditText(this);
    query.setSingleLine(true);
    query.setHint("Cerca nome o tag");
    fields.addView(query);
    android.widget.ListView results=new android.widget.ListView(this);
    fields.addView(results,new LinearLayout.LayoutParams(-1,dp(360)));
    ArrayList<JSONObject> visible=new ArrayList<>();
    ArrayAdapter<String> rows=new ArrayAdapter<>(this,android.R.layout.simple_list_item_1);
    results.setAdapter(rows);
    Runnable search=()->{
      String term=query.getText().toString().trim().toLowerCase(Locale.ROOT);
      visible.clear();
      rows.clear();
      for(int i=0;i<sounds.length();i++){
        JSONObject sound=sounds.optJSONObject(i);
        String name=MobileStore.str(sound,"name");
        String tag=sound.isNull("tag")?"":MobileStore.str(sound,"tag");
        if((name+" "+tag).toLowerCase(Locale.ROOT).contains(term)){
          visible.add(sound);
          rows.add(name+(tag.isEmpty()?" · Senza tag":" · "+tag));
        }
      }
    };
    query.addTextChangedListener(new TextWatcher(){
      public void beforeTextChanged(CharSequence s,int start,int count,int after){}
      public void onTextChanged(CharSequence s,int start,int before,int count){search.run();}
      public void afterTextChanged(Editable edit){}
    });
    AlertDialog picker=new AlertDialog.Builder(this).setTitle("Libreria SFX del PC").setView(fields)
        .setNegativeButton("Chiudi",null).create();
    results.setOnItemClickListener((parent,view,position,id)->sfxActions(visible.get(position),picker,search));
    search.run();
    picker.show();
  }
  private void sfxActions(JSONObject sound,AlertDialog picker,Runnable refresh) {
    String id=MobileStore.str(sound,"id");
    String tag=sound.isNull("tag")?"":MobileStore.str(sound,"tag");
    LinearLayout content=column();
    pad(content);
    EditText field=new EditText(this);
    field.setSingleLine(true);
    field.setHint("Tag SFX");
    field.setText(tag);
    content.addView(field);
    MediaPlayer[] player={null};
    Button preview=btn("Ascolta",PANEL,()->{});
    content.addView(preview);
    preview.setOnClickListener(v->{
      try {
        if(player[0]!=null){
          if(player[0].isPlaying()){player[0].pause();preview.setText("Riprendi");}
          else{player[0].start();preview.setText("Pausa");}
          return;
        }
        MediaPlayer clip=new MediaPlayer();
        player[0]=clip;
        clip.setDataSource(this,android.net.Uri.parse(sync.url()+"/api/sync/sfx/"+id+"/audio"),
            Collections.singletonMap("X-MAF-Key",sync.token()));
        preview.setEnabled(false);
        clip.setOnPreparedListener(ready->{ready.start();preview.setText("Pausa");preview.setEnabled(true);});
        clip.setOnCompletionListener(ready->preview.setText("Riascolta"));
        clip.setOnErrorListener((failed,what,extra)->{
          failed.release();player[0]=null;preview.setText("Ascolta");preview.setEnabled(true);
          toast("Anteprima SFX non disponibile");return true;
        });
        clip.prepareAsync();
      } catch(Exception ex){
        if(player[0]!=null){player[0].release();player[0]=null;}
        preview.setEnabled(true);
        toast("Anteprima SFX non disponibile");
      }
    });
    AlertDialog actions=new AlertDialog.Builder(this).setTitle(MobileStore.str(sound,"name")).setView(content)
        .setNegativeButton("Annulla",null).setNeutralButton("Salva tag",null).setPositiveButton("Inserisci",null).create();
    actions.setOnDismissListener(d->{if(player[0]!=null){player[0].release();player[0]=null;}});
    actions.show();
    for(int button:new int[]{AlertDialog.BUTTON_NEUTRAL,AlertDialog.BUTTON_POSITIVE}){
      actions.getButton(button).setOnClickListener(v->{
        String value=field.getText().toString().trim();
        if(value.isEmpty()){field.setError("Inserisci un tag");return;}
        boolean insert=button==AlertDialog.BUTTON_POSITIVE;
        if(value.equals(tag)){
          actions.dismiss();
          if(insert){picker.dismiss();insertScriptToken("/sfx "+value);}
          return;
        }
        background(()->{
          try {
            JSONObject request=new JSONObject().put("tag",value)
                .put("previous_tag",tag.isEmpty()?JSONObject.NULL:tag);
            sync.post("/api/sync/sfx/"+id+"/tag",request);
            runOnUiThread(()->{
              MobileStore.put(sound,"tag",value);
              actions.dismiss();
              refresh.run();
              if(insert){picker.dismiss();insertScriptToken("/sfx "+value);}
            });
          } catch(Exception ex){runOnUiThread(()->toast("Tag SFX: "+ex.getMessage()));}
        });
      });
    }
  }
  private File avatarFile(String charId){return new File(new File(getFilesDir(),"avatars"),charId+".png");}
  private View characterFace(JSONObject character,int size){
    String id=MobileStore.str(character,"id");File avatar=avatarFile(id);
    if(avatar.exists()){
      android.widget.ImageView image=new android.widget.ImageView(this);
      image.setScaleType(android.widget.ImageView.ScaleType.CENTER_CROP);
      image.setImageURI(android.net.Uri.fromFile(avatar));
      image.setBackground(box(PANEL,12,PURPLE,1));
      image.setClipToOutline(true);
      return image;
    }
    String name=MobileStore.str(character,"name");
    String initials=name.trim().isEmpty()?"?":name.trim().substring(0,1).toUpperCase(java.util.Locale.ROOT);
    TextView fallback=label(initials,20,TEXT,true);fallback.setGravity(Gravity.CENTER);
    fallback.setBackground(box(Color.rgb(68,53,91),12,PURPLE,1));
    return fallback;
  }
  private void insertCharacter(JSONObject character){
    if(editor==null)return;
    String who="@"+MobileStore.str(character,"name");
    insertScriptToken(who+"\n");
    String key="used_"+pid()+"_"+MobileStore.str(character,"id");
    android.content.SharedPreferences prefs=getPreferences(0);
    prefs.edit().putInt(key,prefs.getInt(key,0)+1).apply();
    if(characterShortcutRow!=null)populateCharacterShortcuts(characterShortcutRow);
  }
  private LinearLayout characterShortcutRow;
  private void addCharacterShortcuts(){
    HorizontalScrollView strip=new HorizontalScrollView(this);strip.setHorizontalScrollBarEnabled(false);
    characterShortcutRow=row();characterShortcutRow.setPadding(dp(4),dp(2),dp(4),dp(2));
    populateCharacterShortcuts(characterShortcutRow);
    strip.addView(characterShortcutRow);
    LinearLayout tools=row();tools.setGravity(Gravity.CENTER_VERTICAL);
    tools.addView(strip,new LinearLayout.LayoutParams(0,dp(47),1));
    tools.addView(makeScriptActionIcons(),new LinearLayout.LayoutParams(-2,dp(45)));
    LinearLayout.LayoutParams avatarSpacing=new LinearLayout.LayoutParams(-1,dp(52));
    avatarSpacing.setMargins(dp(5),dp(5),dp(9),dp(4));root.addView(tools,avatarSpacing);
  }
  private void populateCharacterShortcuts(LinearLayout row){
    JSONArray chars=cast.optJSONArray("characters");if(chars==null||chars.length()==0)return;
    ArrayList<JSONObject> sorted=new ArrayList<>();
    for(int i=0;i<chars.length();i++){JSONObject ch=chars.optJSONObject(i);if(ch!=null)sorted.add(ch);}
    android.content.SharedPreferences prefs=getPreferences(0);
    sorted.sort((x,y)->Integer.compare(
      prefs.getInt("used_"+pid()+"_"+MobileStore.str(y,"id"),0),
      prefs.getInt("used_"+pid()+"_"+MobileStore.str(x,"id"),0)));
    row.removeAllViews();
    for(JSONObject character:sorted){
      View face=characterFace(character,40);
      LinearLayout.LayoutParams fp=new LinearLayout.LayoutParams(dp(40),dp(40));fp.setMargins(dp(3),0,dp(9),0);
      row.addView(face,fp);face.setContentDescription("Inserisci "+MobileStore.str(character,"name"));
      face.setOnClickListener(v->{insertCharacter(character);});
    }
  }
  private void insertScriptToken(String token){
    if(editor==null)return;
    Editable e=editor.getText();int pos=Math.max(0,editor.getSelectionStart());
    boolean lineStart=pos==0||e.charAt(pos-1)=='\n';
    String insert=(lineStart?"":"\n")+token+(token.endsWith(" ")||token.endsWith("\n")?"":"\n");
    e.insert(pos,insert);
    editor.setSelection(Math.min(e.length(),pos+(lineStart?0:1)+token.length()));
    editor.requestFocus();
    InputMethodManager keyboard=(InputMethodManager)getSystemService(INPUT_METHOD_SERVICE);
    if(keyboard!=null)keyboard.showSoftInput(editor,InputMethodManager.SHOW_IMPLICIT);
  }
  private void applySyntax(){if(editor==null||styling)return;Editable edit=editor.getText();if(edit.length()>150000)return;styling=true;
    for(ForegroundColorSpan span:edit.getSpans(0,edit.length(),ForegroundColorSpan.class))edit.removeSpan(span);
    for(android.text.style.BackgroundColorSpan span:edit.getSpans(0,edit.length(),android.text.style.BackgroundColorSpan.class))edit.removeSpan(span);
    String[] lines=edit.toString().split("\n",-1);int offset=0;
    for(String raw:lines){String t=raw.trim();int color=t.startsWith("@")?Color.rgb(98,218,151):t.startsWith("/scena")?Color.rgb(95,173,244):t.startsWith("/pausa")?Color.LTGRAY:t.startsWith("/sfx")?Color.rgb(255,134,196):t.startsWith("/musica")?YELLOW:t.startsWith("/ambiente")?Color.rgb(191,145,103):t.startsWith("/")?Color.rgb(249,109,119):TEXT;
      if(!t.isEmpty())edit.setSpan(new ForegroundColorSpan(color),offset,Math.min(offset+raw.length(),edit.length()),Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
      if(t.startsWith("@")&&MobileStore.resolveScriptCharacter(cast.optJSONArray("characters"),t)==null){
        edit.setSpan(new android.text.style.BackgroundColorSpan(Color.rgb(86,41,68)),offset,
            Math.min(offset+raw.length(),edit.length()),Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
      }
      offset+=raw.length()+1;
    }styling=false;
  }
  private void dismissSuggestions(){if(suggestions!=null){suggestions.dismiss();suggestions=null;}}
  private void characterSuggestions(){if(editor==null||!editor.hasFocus())return;int cursor=editor.getSelectionStart();if(cursor<0)return;String content=editor.getText().toString();int start=content.lastIndexOf('\n',Math.max(0,cursor-1))+1;
    if(start>=cursor||content.charAt(start)!='@'){dismissSuggestions();return;}String query=content.substring(start+1,cursor).toLowerCase(Locale.ROOT).trim();if(query.length()>30){dismissSuggestions();return;}
    JSONArray chars=cast.optJSONArray("characters");ArrayList<JSONObject> found=new ArrayList<>();if(chars!=null)for(int i=0;i<chars.length();i++){JSONObject c=chars.optJSONObject(i);if(c!=null&&MobileStore.str(c,"name").toLowerCase(Locale.ROOT).contains(query))found.add(c);}
    if(found.isEmpty()||query.length()==0){dismissSuggestions();return;}dismissSuggestions();LinearLayout list=column();list.setPadding(dp(5),dp(5),dp(5),dp(5));list.setBackground(box(PANEL,8,PURPLE,1));for(int i=0;i<Math.min(found.size(),5);i++){
      JSONObject ch=found.get(i);list.addView(btn(MobileStore.str(ch,"name"),PANEL,()->{Editable edit=editor.getText();edit.replace(start,Math.min(cursor,edit.length()),"@"+MobileStore.str(ch,"name"));dismissSuggestions();}));
    }suggestions=new PopupWindow(list,dp(280),-2,false);suggestions.setBackgroundDrawable(box(PANEL,8,PURPLE,1));suggestions.setOutsideTouchable(true);suggestions.setElevation(dp(9));suggestions.showAsDropDown(editor,dp(10),-dp(160));
  }
  private void chooseCharacterInsert(){JSONArray chars=cast.optJSONArray("characters");if(chars==null||chars.length()==0){toast("Aggiungi prima un personaggio in ⚙ Cast");return;}String[] names=new String[chars.length()];for(int i=0;i<names.length;i++)names[i]=MobileStore.str(chars.optJSONObject(i),"name");new AlertDialog.Builder(this).setTitle("Inserisci personaggio").setItems(names,(d,i)->{if(editor!=null){int pos=Math.max(0,editor.getSelectionStart());insertScriptToken("@"+names[i]);}}).show();}
  private boolean saveEditor(){if(editor==null||active==null)return false;try{String old=MobileStore.str(active,"script"),next=editor.getText().toString();if(!old.equals(next)){active=store.saveScript(active,next);editorDirty=false;}return true;}catch(Exception ex){toast("Impossibile salvare: "+ex.getMessage());return false;}}
  private void showValidation(String text) {
    StringBuilder issues=new StringBuilder();
    String[] rows=text.split("\n",-1);
    JSONArray characters=cast.optJSONArray("characters");
    for(int i=0;i<rows.length;i++){
      String line=rows[i].trim();
      if(line.startsWith("@")&&MobileStore.resolveScriptCharacter(characters,line)==null){
        issues.append("Riga ").append(i+1).append(" · ").append(line).append('\n');
      }
    }
    String message=issues.length()==0?"Tutti i tag personaggio sono riconosciuti.":
        "Questi tag non sono nel cast. Correggili per includere le battute nel doppiaggio.\n\n"+issues;
    new AlertDialog.Builder(this).setTitle("Controllo tag del cast").setMessage(message)
        .setPositiveButton("OK",null).show();
  }
  private void copyWhatsApp(){
    if(active==null)return;
    String script=editor==null?MobileStore.str(active,"script"):editor.getText().toString();
    String formatted=MobileStore.whatsapp(script);
    android.content.ClipboardManager clipboard=(android.content.ClipboardManager)getSystemService(CLIPBOARD_SERVICE);
    clipboard.setPrimaryClip(android.content.ClipData.newPlainText("Sceneggiatura",formatted));toast("Sceneggiatura copiata per WhatsApp");
  }
  private void showStats(){
    if(active==null)return;
    JSONObject temp=MobileStore.obj();MobileStore.put(temp,"script",editor==null?MobileStore.str(active,"script"):editor.getText().toString());
    List<JSONObject> lines=store.parseScript(temp,cast,active.optJSONArray("lines"));
    TreeMap<String,Integer> counts=new TreeMap<>(),voices=new TreeMap<>();
    JSONArray chars=cast.optJSONArray("characters"),actors=cast.optJSONArray("actors");
    for(int i=0;chars!=null&&i<chars.length();i++)counts.put(MobileStore.str(chars.optJSONObject(i),"name"),0);
    for(int i=0;actors!=null&&i<actors.length();i++)voices.put(MobileStore.str(actors.optJSONObject(i),"name"),0);
    for(JSONObject line:lines){String who=MobileStore.characterName(line,cast),voice=MobileStore.actorName(line,active,cast);counts.put(who,counts.getOrDefault(who,0)+1);voices.put(voice,voices.getOrDefault(voice,0)+1);}
    StringBuilder b=new StringBuilder("Battute: "+lines.size()+"\n\nPERSONAGGI\n");
    for(Map.Entry<String,Integer> e:counts.entrySet())b.append(e.getKey()).append(": ").append(e.getValue()).append(" battute\n");
    b.append("\nDOPPIATORI\n");for(Map.Entry<String,Integer> e:voices.entrySet())b.append(e.getKey()).append(": ").append(e.getValue()).append(" battute\n");
    new AlertDialog.Builder(this).setTitle("Statistiche episodio").setMessage(b.toString()).setPositiveButton("OK",null).show();
  }
  private void updateDictationButton(){
    if(dictationButton==null)return;
    dictationButton.setText(dictationActive?"●":"🎙");
    dictationButton.setTextColor(dictationActive?Color.rgb(196,255,80):TEXT);
    dictationButton.setContentDescription(dictationActive?"Ferma dettatura":"Avvia dettatura");
  }
  private void stopDictation(){
    dictationActive=false;updateDictationButton();
    if(speechRecognizer!=null){try{speechRecognizer.cancel();speechRecognizer.destroy();}catch(Exception ignored){}speechRecognizer=null;}
  }
  private void toggleDictation(){
    if(dictationActive){stopDictation();return;}
    if(editor==null)return;
    if(!android.speech.SpeechRecognizer.isRecognitionAvailable(this)){
      toast("Riconoscimento vocale non disponibile");return;
    }
    if(checkSelfPermission(Manifest.permission.RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED){
      requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO},MIC);
      toast("Consenti l'accesso al microfono e riprova");return;
    }
    try{
      speechRecognizer=android.speech.SpeechRecognizer.createSpeechRecognizer(this);
      speechRecognizer.setRecognitionListener(new android.speech.RecognitionListener(){
        public void onReadyForSpeech(Bundle b){dictationActive=true;updateDictationButton();}
        public void onBeginningOfSpeech(){}
        public void onRmsChanged(float rms){}
        public void onBufferReceived(byte[] data){}
        public void onEndOfSpeech(){dictationActive=false;updateDictationButton();}
        public void onError(int code){
          dictationActive=false;updateDictationButton();
          if(code!=android.speech.SpeechRecognizer.ERROR_NO_MATCH &&
             code!=android.speech.SpeechRecognizer.ERROR_SPEECH_TIMEOUT)
            toast("Dettatura non disponibile: codice "+code);
        }
        public void onResults(Bundle bundle){
          ArrayList<String> results=bundle.getStringArrayList(android.speech.SpeechRecognizer.RESULTS_RECOGNITION);
          if(results!=null&&!results.isEmpty()&&editor!=null){
            int cursor=Math.max(0,editor.getSelectionStart());
            editor.getText().insert(cursor,results.get(0)+" ");
          }
          dictationActive=false;updateDictationButton();
        }
        public void onPartialResults(Bundle bundle){}
        public void onEvent(int event,Bundle b){}
      });
      Intent intent=new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
      intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL,RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
      intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE,"it-IT");
      intent.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS,false);
      dictationActive=true;updateDictationButton();
      speechRecognizer.startListening(intent);
    }catch(Exception ex){stopDictation();toast("Dettatura non disponibile: "+ex.getMessage());}
  }
  private void dictate(){Intent intent=new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL,RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE,"it-IT");try{startActivityForResult(intent,DICTATE);}catch(Exception e){toast("Dettatura non disponibile su questo Android");}}
  private void openScriptDocument(boolean export) {
    if(editor==null)return;
    Intent intent=new Intent(export?Intent.ACTION_CREATE_DOCUMENT:Intent.ACTION_OPEN_DOCUMENT);
    intent.addCategory(Intent.CATEGORY_OPENABLE);
    intent.setType("text/plain");
    if(export)intent.putExtra(Intent.EXTRA_TITLE,"sceneggiatura.txt");
    startActivityForResult(intent,export?EXPORT_SCRIPT:IMPORT_SCRIPT);
  }
  private String readScriptDocument(android.net.Uri uri) throws IOException {
    try(InputStream input=getContentResolver().openInputStream(uri);
        ByteArrayOutputStream bytes=new ByteArrayOutputStream()) {
      if(input==null)throw new IOException("File non leggibile");
      byte[] buffer=new byte[8192];
      for(int size;(size=input.read(buffer))!=-1;) {
        if(bytes.size()+size>2000000)throw new IOException("Il file supera 2 MB");
        bytes.write(buffer,0,size);
      }
      return StandardCharsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(bytes.toByteArray()))
          .toString().replaceFirst("^\uFEFF","");
    }
  }
  private void importWord(){Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT);intent.addCategory(Intent.CATEGORY_OPENABLE);intent.setType("application/vnd.openxmlformats-officedocument.wordprocessingml.document");startActivityForResult(intent,IMPORT_WORD);}
  private void chooseAvatar(JSONObject character){
    avatarTarget=MobileStore.str(character,"id");
    Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT);intent.addCategory(Intent.CATEGORY_OPENABLE);
    intent.setType("image/*");startActivityForResult(intent,IMPORT_AVATAR);
  }
  private void backupDocument(boolean export) {
    Intent intent=new Intent(export?Intent.ACTION_CREATE_DOCUMENT:Intent.ACTION_OPEN_DOCUMENT);
    intent.addCategory(Intent.CATEGORY_OPENABLE);
    intent.setType("application/zip");
    if(export)intent.putExtra(Intent.EXTRA_TITLE,"Maleduclasse_backup.zip");
    startActivityForResult(intent,export?EXPORT_BACKUP:IMPORT_BACKUP);
  }
  private void castDocument(boolean export) {
    Intent intent=new Intent(export?Intent.ACTION_CREATE_DOCUMENT:Intent.ACTION_OPEN_DOCUMENT);
    intent.addCategory(Intent.CATEGORY_OPENABLE);
    intent.setType("application/json");
    if(export)intent.putExtra(Intent.EXTRA_TITLE,"Maleduclasse_cast.json");
    startActivityForResult(intent,export?EXPORT_CAST:IMPORT_CAST);
  }
  private void renderCast(){section("Cast e personaggi",TEXT);note("I doppiatori e personaggi sono condivisi tra gli episodi. Ogni episodio può avere assegnazioni diverse.");
    addButton(body,"Esporta cast",PANEL,()->castDocument(true));
    addButton(body,"Importa cast",PANEL,()->castDocument(false));

    addButton(body,"＋ Aggiungi doppiatore",GREEN,()->askText("Nuovo doppiatore","",s->{JSONArray actors=cast.optJSONArray("actors");if(MobileStore.byName(actors,s)!=null){toast("Doppiatore già presente");return;}actors.put(MobileStore.put(MobileStore.put(MobileStore.obj(),"id",MobileStore.id()),"name",s));store.saveCast(cast);show();}));
    JSONArray actors=cast.optJSONArray("actors");for(int i=0;actors!=null&&i<actors.length();i++){JSONObject a=actors.optJSONObject(i);if(a==null)continue;LinearLayout panel=card(PANEL);LinearLayout r=actionRow();TextView title=label("🎙 "+MobileStore.str(a,"name"),16,TEXT,true);r.addView(title,new LinearLayout.LayoutParams(0,-2,1));Button rename=iconButton("✎",PURPLE,()->askText("Rinomina doppiatore",MobileStore.str(a,"name"),name->{
        MobileStore.put(a,"name",name);store.saveCast(cast);show();
      }));
      rename.setContentDescription("Rinomina doppiatore");
      r.addView(rename,new LinearLayout.LayoutParams(dp(45),dp(44)));
      Button delete=iconButton("✕",Color.rgb(249,113,143),()->deleteCastActor(a));
      delete.setContentDescription("Elimina doppiatore");
      LinearLayout.LayoutParams delLp=new LinearLayout.LayoutParams(dp(44),dp(44));delLp.setMargins(dp(7),0,0,0);
      r.addView(delete,delLp);panel.addView(r);}
    addButton(body,"＋ Aggiungi personaggio",PURPLE,()->askText("Nome nuovo personaggio","",s->{JSONArray list=cast.optJSONArray("characters");if(MobileStore.byName(list,s)!=null){toast("Personaggio già presente");return;}list.put(MobileStore.put(MobileStore.put(MobileStore.put(MobileStore.obj(),"id",MobileStore.id()),"name",s),"actor_id",JSONObject.NULL));store.saveCast(cast);show();}));
    JSONArray characters=cast.optJSONArray("characters");for(int i=0;characters!=null&&i<characters.length();i++){
      JSONObject ch=characters.optJSONObject(i);if(ch==null)continue;
      JSONObject linkedActor=MobileStore.byId(actors,MobileStore.str(ch,"actor_id"));
      boolean unassigned=linkedActor==null;
      LinearLayout panel=card(unassigned?Color.rgb(69,30,44):PANEL);
      panel.setBackground(box(unassigned?Color.rgb(69,30,44):PANEL,14,
        unassigned?Color.rgb(235,70,95):Color.rgb(86,66,111),unassigned?2:1));
      LinearLayout identity=row();
      View face=characterFace(ch,44);face.setOnClickListener(v->chooseAvatar(ch));
      face.setContentDescription("Tocca per cambiare foto di "+MobileStore.str(ch,"name"));
      identity.addView(face,new LinearLayout.LayoutParams(dp(44),dp(44)));
      identity.addView(label("@"+MobileStore.str(ch,"name"),16,TEXT,true),new LinearLayout.LayoutParams(0,-2,1));
      Button pencil=btn("✎",PANEL,()->askText("Rinomina personaggio",
        MobileStore.str(ch,"name"),name->{MobileStore.put(ch,"name",name);store.saveCast(cast);show();}));
      pencil.setContentDescription("Rinomina personaggio");
      identity.addView(pencil,new LinearLayout.LayoutParams(dp(44),dp(44)));
      panel.addView(identity);
      JSONObject actor=linkedActor;
      panel.addView(label(actor==null?"● Nessun doppiatore assegnato":"Doppiatore: "+MobileStore.str(actor,"name"),
        13,actor==null?Color.rgb(255,132,150):Color.LTGRAY,false));
      LinearLayout actions=actionRow();
      Button assign=btn("Assegna voce",PURPLE,()->chooseActor(ch,null));
      actions.addView(assign,new LinearLayout.LayoutParams(0,dp(44),1));
      Button remove=iconButton("✕",Color.rgb(249,113,143),()->deleteCastCharacter(ch));
      LinearLayout.LayoutParams rlp=new LinearLayout.LayoutParams(dp(45),dp(44));
      rlp.setMargins(dp(10),0,0,0);actions.addView(remove,rlp);
      panel.addView(actions);
    }
  }
  private static JSONArray withoutId(JSONArray source,String id){
    JSONArray result=MobileStore.array();
    if(source!=null)for(int i=0;i<source.length();i++){
      JSONObject x=source.optJSONObject(i);
      if(x!=null&&!id.equals(MobileStore.str(x,"id")))result.put(x);
    }
    return result;
  }
  private void deleteCastActor(JSONObject actor){
    String id=MobileStore.str(actor,"id"),name=MobileStore.str(actor,"name");
    JSONArray chars=cast.optJSONArray("characters");
    if(chars!=null)for(int i=0;i<chars.length();i++){
      JSONObject ch=chars.optJSONObject(i);
      if(ch!=null&&id.equals(MobileStore.str(ch,"actor_id"))){
        toast("Doppiatore ancora assegnato: rimuovi prima le assegnazioni");return;
      }
    }
    for(JSONObject project:store.projects()){
      JSONArray overrides=project.optJSONArray("overrides");
      if(overrides!=null)for(int i=0;i<overrides.length();i++){
        JSONObject ov=overrides.optJSONObject(i);
        if(ov!=null&&id.equals(MobileStore.str(ov,"actor_id"))){
          toast("Doppiatore utilizzato in un episodio: rimuovi prima la voce episodio");return;
        }
      }
    }
    confirm("Eliminare doppiatore?","Eliminare "+name+" dal cast condiviso?","Elimina",()->{
      MobileStore.put(cast,"actors",withoutId(cast.optJSONArray("actors"),id));store.saveCast(cast);show();
    });
  }
  private void deleteCastCharacter(JSONObject character){
    String id=MobileStore.str(character,"id"),name=MobileStore.str(character,"name");
    for(JSONObject project:store.projects()){
      JSONArray lines=project.optJSONArray("lines");
      if(lines!=null)for(int i=0;i<lines.length();i++){
        JSONObject line=lines.optJSONObject(i);
        if(line!=null&&id.equals(MobileStore.str(line,"character_id"))){
          toast("Personaggio usato nelle battute: correggi prima i copioni");return;
        }
      }
      JSONArray overrides=project.optJSONArray("overrides");
      if(overrides!=null)for(int i=0;i<overrides.length();i++){
        JSONObject ov=overrides.optJSONObject(i);
        if(ov!=null&&id.equals(MobileStore.str(ov,"character_id"))){
          toast("Personaggio assegnato in un episodio: rimuovi prima l'assegnazione");return;
        }
      }
      if(MobileStore.str(project,"script").contains("@"+name)){
        toast("Personaggio citato nel copione: correggi prima il testo");return;
      }
    }
    confirm("Eliminare personaggio?","Eliminare "+name+" dal cast condiviso?","Elimina",()->{
      MobileStore.put(cast,"characters",withoutId(cast.optJSONArray("characters"),id));store.saveCast(cast);show();
    });
  }
  private void chooseActor(JSONObject character,JSONObject projectOverride){JSONArray actors=cast.optJSONArray("actors");String[] choices=new String[(actors==null?0:actors.length())+1];choices[0]="Non assegnato";for(int i=1;i<choices.length;i++)choices[i]=MobileStore.str(actors.optJSONObject(i-1),"name");new AlertDialog.Builder(this).setTitle(projectOverride==null?"Voce principale":"Voce per questo episodio").setItems(choices,(d,which)->{
      Object actorId=which==0?JSONObject.NULL:MobileStore.str(actors.optJSONObject(which-1),"id");if(projectOverride==null){MobileStore.put(character,"actor_id",actorId);store.saveCast(cast);}else{
        JSONArray old=projectOverride.optJSONArray("overrides"),next=MobileStore.array();if(old!=null)for(int i=0;i<old.length();i++){JSONObject entry=old.optJSONObject(i);if(entry!=null&&!MobileStore.str(entry,"character_id").equals(MobileStore.str(character,"id")))next.put(entry);}
        if(which!=0){JSONObject entry=MobileStore.obj();MobileStore.put(entry,"character_id",MobileStore.str(character,"id"));MobileStore.put(entry,"actor_id",actorId);next.put(entry);}MobileStore.put(projectOverride,"overrides",next);MobileStore.put(projectOverride,"dirty",true);store.saveProject(projectOverride);
      }show();
    }).show();}
  private void openDubbingFilter(View anchor){
    choiceSheet("Filtra le battute",new String[]{"Doppiatore","Personaggio","Mostra tutte"},which->{
      if(which==2){actorFilter="Tutti";show();return;}
      boolean voice=which==0;
      ArrayList<String> names=new ArrayList<>();
      JSONArray lines=active==null?null:active.optJSONArray("lines");
      if(lines!=null)for(int i=0;i<lines.length();i++){
        JSONObject line=lines.optJSONObject(i);if(line==null)continue;
        String name=voice?MobileStore.actorName(line,active,cast):MobileStore.characterName(line,cast);
        if(!names.contains(name))names.add(name);
      }
      Collections.sort(names);
      choiceSheet(voice?"Scegli doppiatore":"Scegli personaggio",names.toArray(new String[0]),index->{
        actorFilter=(voice?"Doppiatore: ":"Personaggio: ")+names.get(index);show();
      });
    });
  }
  private boolean lineMatchesFilter(JSONObject line){
    if(actorFilter.equals("Tutti"))return true;
    if(actorFilter.startsWith("Doppiatore: "))return actorFilter.substring(12).equals(MobileStore.actorName(line,active,cast));
    if(actorFilter.startsWith("Personaggio: "))return actorFilter.substring(13).equals(MobileStore.characterName(line,cast));
    // Legacy filter stored from the previous alpha.
    return actorFilter.equals(MobileStore.actorName(line,active,cast));
  }
  private void sendTimelineToPc(){
    if(active==null)return;
    if(recordingPending||recorder!=null){toast("Completa prima la registrazione");return;}
    if(syncBusy){toast("Sincronizzazione già in corso");return;}
    syncBusy=true;
    background(()->{
      try{
        // Always send pending edits and accepted takes before assembling.
        MobileSync.Result result=sync.synchronizeAll();
        JSONObject assembly=sync.post("/api/sync/projects/"+pid()+"/assemble",MobileStore.obj());
        runOnUiThread(()->{
          syncBusy=false;pcOnline=true;updateConnectionDot();
          toast("Timeline PC aggiornata · "+assembly.optInt("inserted",0)+" nuove clip");
        });
      }catch(Exception ex){runOnUiThread(()->{syncBusy=false;pcOnline=false;updateConnectionDot();toast("Invio timeline non riuscito: "+ex.getMessage());});}
    });
  }
  private void openDubbingSearch(){
    EditText query=new EditText(this);query.setTextColor(TEXT);
    query.setSingleLine(true);query.setText(dubbingSearch);query.setHint("Cerca una parola della battuta");
    query.setHintTextColor(Color.rgb(145,130,165));
    query.setPadding(dp(12),dp(13),dp(12),dp(13));
    query.setBackground(box(Color.rgb(32,26,46),12,PURPLE,1));
    LinearLayout wrap=column();wrap.setPadding(dp(20),dp(12),dp(20),dp(12));wrap.addView(query);
    new AlertDialog.Builder(this).setTitle("Cerca battuta").setView(wrap)
      .setPositiveButton("Cerca",(dialog,which)->{
        dubbingSearch=query.getText().toString().trim();show();
      }).setNeutralButton("Mostra tutte",(dialog,which)->{dubbingSearch="";show();})
      .setNegativeButton("Annulla",null).show();
  }
  private void importTakeForLine(String id){
    if(active==null||id==null||id.isEmpty())return;
    importTakeTargetLine=id;
    Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT);
    intent.addCategory(Intent.CATEGORY_OPENABLE);intent.setType("audio/*");
    startActivityForResult(intent,IMPORT_TAKE);
  }
  private void refreshDubbingOverview(){
    if(!"Doppiaggio".equals(page)||active==null||body==null)return;
    // Rebuild only the dubbing contents; do not reinitialize the project or
    // interfere with the record dialog, audio engine or sync.
    body.removeAllViews();
    renderDubbing();
  }
  private void renderDubbing(){
    if(active==null){section("Doppiaggio",TEXT);return;}
    LinearLayout top=row();
    TextView title=label("Doppiaggio",20,TEXT,true);top.addView(title,new LinearLayout.LayoutParams(0,-2,1));
    Button search=iconButton("⌕",YELLOW,()->openDubbingSearch());
    search.setTextSize(27);search.setContentDescription("Cerca battuta per parola chiave");
    LinearLayout.LayoutParams searchLp=new LinearLayout.LayoutParams(dp(46),dp(45));
    searchLp.setMargins(0,0,dp(14),0);top.addView(search,searchLp);
    Button filter=iconButton("☷",PURPLE,()->{});
    filter.setTextSize(24);filter.setContentDescription("Filtra per doppiatore o personaggio");
    filter.setOnClickListener(v->openDubbingFilter(v));
    top.addView(filter,new LinearLayout.LayoutParams(dp(46),dp(45)));
    body.addView(top);
    if(!dubbingSearch.isEmpty()){
      TextView query=label("⌕  "+dubbingSearch+"    ✕",13,YELLOW,true);
      query.setPadding(dp(8),dp(10),dp(8),dp(10));
      query.setOnClickListener(v->{dubbingSearch="";show();});
      body.addView(query);
    }
    if(!actorFilter.equals("Tutti")){
      TextView activeFilter=label(actorFilter+"   ×",12,Color.rgb(177,155,219),false);
      activeFilter.setOnClickListener(v->{actorFilter="Tutti";show();});body.addView(activeFilter);
    }
    JSONArray lines=active.optJSONArray("lines");
    int ready=0,total=0;LinearLayout cells=column();
    if(lines!=null)for(int i=0;i<lines.length();i++){
      JSONObject line=lines.optJSONObject(i);if(line==null||!lineMatchesFilter(line)||
        (!dubbingSearch.trim().isEmpty()&&!MobileStore.str(line,"text")
        .toLowerCase(java.util.Locale.ROOT).contains(dubbingSearch.trim().toLowerCase(java.util.Locale.ROOT))))continue;
      total++;String id=MobileStore.str(line,"id");
      File[] takes=store.takes(pid(),id);
      // A confirmed file is the source of truth for the red/green dubbing card.
      boolean complete=takes.length>0&&!"rerecord".equals(MobileStore.str(line,"status"));
      if(complete)ready++;
      // Keep the approved red/green cells and yellow selection stroke unchanged.
      LinearLayout cell=column();cell.setPadding(dp(13),dp(12),dp(13),dp(12));
      cell.setBackground(box(complete?GREEN:RED,9,
        id.equals(selectedLine)?PURPLE:Color.rgb(75,61,83),id.equals(selectedLine)?4:1));
      cell.addView(label(MobileStore.characterName(line,cast)+"   ·   "+MobileStore.actorName(line,active,cast)+"   ·   "+takes.length+" take",13,TEXT,true));
      cell.addView(label(MobileStore.str(line,"text"),16,TEXT,false));
      LinearLayout importRow=row();importRow.setGravity(Gravity.RIGHT|Gravity.CENTER_VERTICAL);
      Button file=iconButton("⇩",YELLOW,()->importTakeForLine(id));
      file.setTextSize(20);file.setContentDescription("Importa take audio per questa battuta");
      importRow.addView(file,new LinearLayout.LayoutParams(dp(43),dp(39)));
      cell.addView(importRow);
      cell.setOnClickListener(v->{selectedLine=id;showTakeDialog(line);});
      LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);
      lp.setMargins(0,dp(4),0,dp(5));cells.addView(cell,lp);
    }
    body.addView(label(ready+" / "+total+" battute completate",12,Color.rgb(163,162,173),false));
    body.addView(cells);
    Button finish=btn("✓  Invia alla timeline su PC",PURPLE,this::sendTimelineToPc);
    finish.setTextSize(15);
    LinearLayout.LayoutParams fp=new LinearLayout.LayoutParams(-1,dp(55));
    fp.setMargins(0,dp(17),0,dp(6));body.addView(finish,fp);
  }


  private ArrayList<JSONObject> characterLines(JSONObject current){
    ArrayList<JSONObject> result=new ArrayList<>();
    if(active==null)return result;
    JSONArray all=active.optJSONArray("lines");
    String charId=MobileStore.str(current,"character_id");
    String display=MobileStore.characterName(current,cast);
    if(all!=null)for(int i=0;i<all.length();i++){
      JSONObject item=all.optJSONObject(i);if(item==null)continue;
      if((!charId.isEmpty()&&charId.equals(MobileStore.str(item,"character_id")))||
          (charId.isEmpty()&&display.equals(MobileStore.characterName(item,cast))))result.add(item);
    }
    return result;
  }
  private void navigateDeck(JSONObject current,int movement){
    if(recorder!=null||recordingPending){toast("Conferma prima la registrazione in corso");return;}
    ArrayList<JSONObject> lines=characterLines(current);
    int currentIndex=-1;
    for(int i=0;i<lines.size();i++)if(MobileStore.str(lines.get(i),"id").equals(MobileStore.str(current,"id"))){currentIndex=i;break;}
    int next=currentIndex+movement;
    if(next<0||next>=lines.size()){toast("Non ci sono altre battute di questo personaggio");return;}
    selectedTakeName="";showTakeDialog(lines.get(next));
  }
  private void shiftDeckTake(JSONObject line,int direction){
    if(recorder!=null||recordingPending)return;
    File[] takes=store.takes(pid(),MobileStore.str(line,"id"));if(takes.length<=1)return;
    int current=takes.length-1;
    for(int i=0;i<takes.length;i++)if(takes[i].getName().equals(selectedTakeName)){current=i;break;}
    current=(current+direction+takes.length)%takes.length;
    selectedTakeName=takes[current].getName();showTakeDialog(line);
  }
  private void installDeckGestures(View area,JSONObject line){
    area.setOnTouchListener(new View.OnTouchListener(){
      float x,y;
      @Override public boolean onTouch(View v,MotionEvent e){
        if(e.getActionMasked()==MotionEvent.ACTION_DOWN){x=e.getX();y=e.getY();return true;}
        if(e.getActionMasked()==MotionEvent.ACTION_UP){
          float dx=e.getX()-x,dy=e.getY()-y;
          if(Math.abs(dy)>dp(38)&&Math.abs(dy)>Math.abs(dx)*1.1f){
            navigateDeck(line,dy<0?1:-1);return true;
          }
          if(Math.abs(dx)>dp(38)&&Math.abs(dx)>Math.abs(dy)*1.1f){
            shiftDeckTake(line,dx<0?1:-1);return true;
          }
          return true;
        }return true;
      }
    });
  }
  private long audioLength(File file){
    if(file==null)return 0;
    android.media.MediaMetadataRetriever meta=new android.media.MediaMetadataRetriever();
    try{
      meta.setDataSource(file.getAbsolutePath());
      String ms=meta.extractMetadata(android.media.MediaMetadataRetriever.METADATA_KEY_DURATION);
      return ms==null?0:Long.parseLong(ms);
    }catch(Exception ignored){return 0;}
    finally{try{meta.release();}catch(Exception ignored){}}
  }
  private void seekDeck(File source,int progress){
    if(source==null)return;
    try{
      if(player==null||!source.equals(activePlayFile)){
        if(player!=null){try{player.stop();player.release();}catch(Exception ignored){}player=null;}
        resetPlayerButton();player=new MediaPlayer();
        player.setDataSource(source.getAbsolutePath());player.prepare();activePlayFile=source;
        player.setOnCompletionListener(p->{p.release();player=null;activePlayFile=null;resetPlayerButton();});
      }
      player.seekTo((int)(player.getDuration()*progress/1000L));
    }catch(Exception ex){toast("Impossibile scorrere audio: "+ex.getMessage());}
  }

  // Context follows the complete script, never the actor-filtered dubbing deck.
  private JSONObject adjacentScriptLine(String lineId,int offset){
    if(active==null)return null;
    JSONArray all=active.optJSONArray("lines");
    if(all==null)return null;
    for(int i=0;i<all.length();i++){
      JSONObject current=all.optJSONObject(i);
      if(current!=null&&lineId.equals(MobileStore.str(current,"id"))){
        int neighbor=i+offset;
        return neighbor>=0&&neighbor<all.length()?all.optJSONObject(neighbor):null;
      }
    }
    return null;
  }
  private File contextAudio(JSONObject line){
    if(line==null)return null;
    String id=MobileStore.str(line,"id");
    if(id.isEmpty())return null;
    File[] takes=store.takes(pid(),id);
    if(takes.length==0)return null;
    for(File take:takes){
      if(take.exists()&&store.isPreferred(pid(),id,take.getName()))return take;
    }
    for(int i=takes.length-1;i>=0;i--)if(takes[i].exists())return takes[i];
    return null;
  }
  private Button contextPlayButton(JSONObject neighbor,boolean previous){
    File audio=contextAudio(neighbor);
    String direction=previous?"precedente":"successiva";
    final Button[] holder=new Button[1];
    Button button=iconButton(previous?"◀":"▶",YELLOW,()->{
      if(recorder!=null){toast("Ferma la registrazione prima di ascoltare il contesto");return;}
      if(recordingPending){toast("Conferma o scarta la take prima di ascoltare il contesto");return;}
      File current=contextAudio(neighbor);
      if(current==null){toast("Battuta "+direction+" non ancora registrata");return;}
      playTake(current,holder[0]);
    });
    holder[0]=button;
    button.setEnabled(audio!=null);
    button.setAlpha(audio!=null?1f:0.30f);
    button.setContentDescription(audio==null?"Battuta "+direction+" non registrata":"Ascolta battuta "+direction+" di "+MobileStore.characterName(neighbor,cast));
    return button;
  }
  private void showTakeDialog(JSONObject requestedLine){
    if(active==null||requestedLine==null)return;
    String requestedId=MobileStore.str(requestedLine,"id");
    ArrayList<JSONObject> lines=characterLines(requestedLine);
    if(lines.isEmpty()){toast("Nessuna battuta per questo personaggio");return;}
    String character=MobileStore.characterName(requestedLine,cast);
    String characterKey=pid()+":"+MobileStore.str(requestedLine,"character_id")+":"+character;
    boolean sameDeck=characterKey.equals(deckCharacterKey);
    int priorScroll=takeDialog!=null&&takeDialog.isShowing()&&deckScroller!=null&&sameDeck
      ?deckScroller.getScrollY():-1;
    if(takeDialog!=null&&takeDialog.isShowing()){
      // Internal re-render (after REC, confirm or take selection) is not an exit.
      takeDialog.setOnDismissListener(null);takeDialog.dismiss();
    }
    if(deckSeekTick!=null)ui.removeCallbacks(deckSeekTick);
    if(player!=null){
      try{player.stop();player.release();}catch(Exception ignored){}
      player=null;activePlayFile=null;
    }
    activePlayButton=null;
    deckCharacterKey=characterKey;
    deckRecordButtons.clear();deckCurrentAudio.clear();deckTimers.clear();
    ScrollView scroll=new ScrollView(this);
    scroll.setFillViewport(false);scroll.setVerticalScrollBarEnabled(false);
    scroll.setBackgroundColor(Color.rgb(17,13,27));deckScroller=scroll;
    LinearLayout content=column();content.setPadding(dp(16),dp(17),dp(16),dp(40));
    scroll.addView(content);
    TextView heading=label(character,29,YELLOW,true);heading.setGravity(Gravity.CENTER);
    content.addView(heading,new LinearLayout.LayoutParams(-1,dp(54)));
    TextView subhead=label(lines.size()+" battute · scorri per registrarle",12,Color.rgb(194,177,213),false);
    subhead.setGravity(Gravity.CENTER);content.addView(subhead);
    java.util.Map<String,View> lineCards=new java.util.HashMap<>();
    int completed=0;
    for(int index=0;index<lines.size();index++){
      final JSONObject item=lines.get(index);
      final String lid=MobileStore.str(item,"id");
      final int sequence=index+1;
      File[] takes=store.takes(pid(),lid);
      boolean complete=takes.length>0&&!"rerecord".equals(MobileStore.str(item,"status"));
      if(complete)completed++;
      String selectedName=deckTakeSelection.get(lid);
      File chosen=null;
      for(File take:takes)if(take.getName().equals(selectedName)){chosen=take;break;}
      if(chosen==null&&takes.length>0){
        chosen=takes[takes.length-1];deckTakeSelection.put(lid,chosen.getName());
      }
      boolean pending=recordingPending&&lid.equals(recordingLine);
      File audio=pending?recordingFile:chosen;
      boolean preferred=chosen!=null&&store.isPreferred(pid(),lid,chosen.getName());
      boolean provisional=chosen!=null&&store.isProvisional(pid(),lid,chosen.getName());
      deckCurrentAudio.put(lid,audio);
      LinearLayout card=column();card.setPadding(dp(12),dp(15),dp(12),dp(16));
      card.setBackground(box(Color.rgb(31,24,43),20,
        complete?Color.rgb(61,182,124):Color.rgb(173,63,91),2));
      LinearLayout.LayoutParams cardLp=new LinearLayout.LayoutParams(-1,-2);
      cardLp.setMargins(0,dp(17),0,dp(8));content.addView(card,cardLp);
      lineCards.put(lid,card);
      TextView count=label("BATTUTA "+sequence+" DI "+lines.size(),14,Color.rgb(201,179,234),true);
      count.setGravity(Gravity.CENTER);card.addView(count);
      TextView sentence=label(MobileStore.str(item,"text"),20,TEXT,true);
      sentence.setGravity(Gravity.CENTER);
      LinearLayout.LayoutParams sentenceLp=new LinearLayout.LayoutParams(-1,-2);
      sentenceLp.setMargins(dp(3),dp(11),dp(3),dp(5));card.addView(sentence,sentenceLp);
      final int diameter=Math.min(dp(242),getResources().getDisplayMetrics().widthPixels-dp(166));
      FrameLayout dial=new FrameLayout(this);
      RecorderDialView ring=new RecorderDialView(this);
      ring.state(complete,recorder!=null&&lid.equals(recordingLine),pending);
      dial.addView(ring,new FrameLayout.LayoutParams(-1,-1));
      LinearLayout dialContent=column();dialContent.setGravity(Gravity.CENTER);
      dial.addView(dialContent,new FrameLayout.LayoutParams(-1,-1));
      LinearLayout mainControls=row();mainControls.setGravity(Gravity.CENTER);
      Button accept=iconButton("✓",Color.rgb(77,235,151),()->{
        if(recorder!=null){toast("Ferma prima la registrazione");return;}
        if(recordingPending&&lid.equals(recordingLine))completeReview(item,true);
        else toast("Take già confermata");
      });
      accept.setTextSize(26);
      mainControls.addView(accept,new LinearLayout.LayoutParams(dp(53),dp(53)));
      Button center=new Button(this);center.setAllCaps(false);
      center.setTypeface(Typeface.DEFAULT,Typeface.BOLD);center.setTextColor(Color.WHITE);
      deckRecordButtons.put(lid,center);
      center.setOnClickListener(v->{
        if(recorder!=null){
          if(lid.equals(recordingLine))stopRecord();
          else toast("Termina prima la registrazione in corso");
        }else if(recordingPending){
          if(!lid.equals(recordingLine))toast("Conferma o scarta la take ancora in sospeso");
          else{
            File preview=deckCurrentAudio.get(lid);
            if(preview!=null&&preview.exists()){activePlayButton=center;playTake(preview,center);}
          }
        }else if(deckArmedLines.contains(lid)){
          // Second, explicit tap on REC: + never switches on the microphone.
          startRecord(lid,false);
        }else{
          File source=deckCurrentAudio.get(lid);
          if(source!=null&&source.exists()){
            activePlayButton=center;playTake(source,center);
          }else startRecord(lid,false);
        }
      });
      LinearLayout.LayoutParams centerLp=new LinearLayout.LayoutParams(dp(106),dp(106));
      centerLp.setMargins(dp(6),0,dp(6),0);mainControls.addView(center,centerLp);
      Button reject=iconButton("✕",Color.rgb(255,115,144),()->{
        if(recorder!=null){toast("Ferma prima la registrazione");return;}
        if(recordingPending&&lid.equals(recordingLine)){completeReview(item,false);return;}
        File source=deckCurrentAudio.get(lid);
        if(source==null)return;
        confirm("Eliminare questa take?","Le altre take della battuta restano disponibili.",
          "Elimina",()->{
            if(source.delete()){
              store.queueDeletion(pid(),lid,source.getName());
              deckTakeSelection.remove(lid);
              refreshDubbingOverview();
              showTakeDialog(item);
            }else toast("Impossibile eliminare la registrazione");
          });
      });
      reject.setTextSize(26);
      mainControls.addView(reject,new LinearLayout.LayoutParams(dp(53),dp(53)));
      dialContent.addView(mainControls);
      Chronometer timer=new Chronometer(this);
      timer.setTextColor(TEXT);timer.setTextSize(23);
      timer.setTypeface(Typeface.MONOSPACE,Typeface.BOLD);timer.setGravity(Gravity.CENTER);
      deckTimers.put(lid,timer);
      if(recorder!=null&&lid.equals(recordingLine)){
        timer.setBase(deckRecordStartMs>0?deckRecordStartMs:SystemClock.elapsedRealtime());
        timer.start();
      }else if(audio!=null){
        long dur=pending?deckLastDurationMs:audioLength(audio);
        timer.setBase(SystemClock.elapsedRealtime()-dur);
      }else timer.setBase(SystemClock.elapsedRealtime());
      dialContent.addView(timer,new LinearLayout.LayoutParams(-1,dp(42)));
      LinearLayout extras=row();extras.setGravity(Gravity.CENTER);
      Button star=iconButton((pending?pendingPreferred:preferred)?"★":"☆",YELLOW,()->{
        if(pending){pendingPreferred=!pendingPreferred;showTakeDialog(item);}
        else{
          File src=deckCurrentAudio.get(lid);
          if(src!=null){store.setPreferred(pid(),lid,src.getName());showTakeDialog(item);}
        }
      });
      star.setTextSize(24);extras.addView(star,new LinearLayout.LayoutParams(dp(47),dp(46)));
      Button extra=iconButton("+",PURPLE,()->{
        if(recorder!=null||recordingPending){
          toast("Conferma prima la registrazione corrente");return;
        }
        // Arm another take, but leave the audio recorder stopped.
        deckArmedLines.add(lid);
        Chronometer clock=deckTimers.get(lid);
        if(clock!=null){clock.stop();clock.setBase(SystemClock.elapsedRealtime());}
        if(player!=null){
          try{player.stop();player.release();}catch(Exception ignored){}
          player=null;activePlayFile=null;resetPlayerButton();
        }
        renderRecorderState();
      });
      extra.setContentDescription("Registra un'altra take");
      extra.setTextSize(24);
      LinearLayout.LayoutParams extraLp=new LinearLayout.LayoutParams(dp(47),dp(46));
      extraLp.setMargins(dp(8),0,dp(8),0);extras.addView(extra,extraLp);
      Button provisionalButton=iconButton((pending?recordingProvisional:provisional)?"◷":"◴",PURPLE,()->{
        if(pending){recordingProvisional=!recordingProvisional;showTakeDialog(item);}
        else{
          File src=deckCurrentAudio.get(lid);
          if(src!=null){store.setProvisional(pid(),lid,src.getName(),!provisional);showTakeDialog(item);}
        }
      });
      provisionalButton.setTextSize(28);
      extras.addView(provisionalButton,new LinearLayout.LayoutParams(dp(47),dp(46)));
      dialContent.addView(extras);
      LinearLayout.LayoutParams dialLp=new LinearLayout.LayoutParams(diameter,diameter);
      dialLp.gravity=Gravity.CENTER;dialLp.setMargins(0,dp(9),0,dp(7));
      // Side controls preview adjacent lines in the original script, not this character's filtered list.
      LinearLayout contextRow=row();contextRow.setGravity(Gravity.CENTER);
      Button previousPlay=contextPlayButton(adjacentScriptLine(lid,-1),true);
      Button nextPlay=contextPlayButton(adjacentScriptLine(lid,1),false);
      contextRow.addView(previousPlay,new LinearLayout.LayoutParams(dp(43),dp(51)));
      contextRow.addView(dial,dialLp);
      contextRow.addView(nextPlay,new LinearLayout.LayoutParams(dp(43),dp(51)));
      card.addView(contextRow,new LinearLayout.LayoutParams(-1,-2));
      if(pending){
        TextView pendingLabel=label("TAKE DA CONFERMARE",12,YELLOW,true);
        pendingLabel.setGravity(Gravity.CENTER);card.addView(pendingLabel);
        card.addView(waveformPreview(),new LinearLayout.LayoutParams(-1,dp(48)));
      }
      if(audio!=null){
        LinearLayout playbackRow=row();playbackRow.setGravity(Gravity.CENTER_VERTICAL);
        Button play=iconButton("▶",YELLOW,()->{});
        play.setOnClickListener(v->{
          activePlayButton=play;playTake(audio,play);
        });
        playbackRow.addView(play,new LinearLayout.LayoutParams(dp(43),dp(43)));
        SeekBar seek=new SeekBar(this);seek.setMax(1000);
        seek.setProgressTintList(ColorStateList.valueOf(PURPLE));
        seek.setThumbTintList(ColorStateList.valueOf(YELLOW));
        playbackRow.addView(seek,new LinearLayout.LayoutParams(0,dp(43),1));
        TextView duration=label((audioLength(audio)/1000)+"s",11,TEXT,false);
        playbackRow.addView(duration);
        seek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener(){
          public void onProgressChanged(SeekBar bar,int progress,boolean fromUser){
            if(fromUser)seekDeck(audio,progress);
          }
          public void onStartTrackingTouch(SeekBar bar){}
          public void onStopTrackingTouch(SeekBar bar){}
        });
        card.addView(playbackRow);
        // The callback only updates while this card's file is playing.
        Runnable refresh=new Runnable(){
          @Override public void run(){
            if(!playbackRow.isAttachedToWindow())return;
            if(player!=null&&audio.equals(activePlayFile)){
              try{
                int dur=player.getDuration(),at=player.getCurrentPosition();
                if(dur>0)seek.setProgress((int)(1000L*at/dur));
              }catch(Exception ignored){}
            }
            ui.postDelayed(this,210);
          }
        };
        ui.postDelayed(refresh,210);
      }
      if(takes.length>0){
        TextView labelTakes=label("LE TUE TAKE",11,Color.rgb(200,178,232),true);
        card.addView(labelTakes);
        HorizontalScrollView selector=new HorizontalScrollView(this);
        selector.setHorizontalScrollBarEnabled(false);
        LinearLayout chips=row();chips.setPadding(0,dp(7),0,dp(5));
        for(int n=0;n<takes.length;n++){
          File take=takes[n];
          boolean selected=chosen!=null&&take.getName().equals(chosen.getName());
          Button chip=btn("Take "+(n+1)+(store.isPreferred(pid(),lid,take.getName())?" ★":""),selected?YELLOW:PURPLE,()->{
            if(recordingPending||recorder!=null){toast("Completa prima la registrazione");return;}
            deckTakeSelection.put(lid,take.getName());
            showTakeDialog(item);
          });
          chip.setTextColor(selected?YELLOW:TEXT);
          LinearLayout.LayoutParams cp=new LinearLayout.LayoutParams(-2,dp(41));
          cp.setMargins(dp(2),0,dp(7),0);chips.addView(chip,cp);
        }
        selector.addView(chips);card.addView(selector);
      }
    }
    TextView result;
    if(completed==lines.size()&&!recordingPending){
      result=label("✓  DOPPIAGGI COMPLETATI",17,Color.rgb(87,238,151),true);
    }else{
      result=label(completed+" / "+lines.size()+" battute completate",
        14,Color.rgb(197,179,217),true);
    }
    result.setGravity(Gravity.CENTER);
    LinearLayout.LayoutParams resultLp=new LinearLayout.LayoutParams(-1,dp(65));
    resultLp.setMargins(0,dp(14),0,dp(8));content.addView(result,resultLp);
    // Read-only context with access to the entire screenplay.
    String script=MobileStore.str(active,"script");
    if(!script.isEmpty()){
      TextView contextLabel=label("CONTESTO DEL COPIONE",12,Color.rgb(194,166,232),true);
      content.addView(contextLabel);
      ScrollView context=new ScrollView(this);context.setFillViewport(false);
      context.setVerticalScrollBarEnabled(true);context.setNestedScrollingEnabled(true);
      context.setBackground(box(Color.rgb(34,28,49),14,Color.rgb(111,78,160),1));
      TextView text=label(script,13,TEXT,false);
      text.setPadding(dp(12),dp(11),dp(12),dp(11));context.addView(text);
      context.setOnTouchListener((v,e)->{
        if(e.getActionMasked()==MotionEvent.ACTION_DOWN||
           e.getActionMasked()==MotionEvent.ACTION_MOVE)
          v.getParent().requestDisallowInterceptTouchEvent(true);
        if(e.getActionMasked()==MotionEvent.ACTION_UP||
           e.getActionMasked()==MotionEvent.ACTION_CANCEL)
          v.getParent().requestDisallowInterceptTouchEvent(false);
        return false;
      });
      LinearLayout.LayoutParams contextLp=new LinearLayout.LayoutParams(-1,dp(130));
      contextLp.setMargins(0,dp(8),0,dp(5));content.addView(context,contextLp);
    }
    takeDialog=new AlertDialog.Builder(this).setView(scroll).create();
    takeDialog.setCancelable(recorder==null&&!recordingPending);
    takeDialog.setCanceledOnTouchOutside(recorder==null&&!recordingPending);
    final java.util.ArrayList<Chronometer> ownTimers=new java.util.ArrayList<>(deckTimers.values());
    takeDialog.setOnDismissListener(d->{
      for(Chronometer timer:ownTimers)timer.stop();
      deckArmedLines.clear();
      // On the real exit, the cards behind this dialog must already be current.
      refreshDubbingOverview();
    });
    takeDialog.show();
    takeDialog.getWindow().setBackgroundDrawableResource(android.R.color.transparent);
    takeDialog.getWindow().setLayout(-1,-1);
    // Rebuild after a state change without jumping to the first dialogue.
    final View focused=lineCards.get(requestedId);
    scroll.post(()->{
      if(priorScroll>=0)scroll.scrollTo(0,priorScroll);
      else if(focused!=null)scroll.smoothScrollTo(0,Math.max(0,focused.getTop()-dp(8)));
    });
    renderRecorderState();
  }
  private void renderRecorderState(){
    for(java.util.Map.Entry<String,Button> entry:deckRecordButtons.entrySet()){
      String lid=entry.getKey();Button button=entry.getValue();
      if(button==null)continue;
      boolean live=recorder!=null&&lid.equals(recordingLine);
      boolean armed=deckArmedLines.contains(lid)&&!live;
      File current=deckCurrentAudio.get(lid);
      boolean hasAudio=current!=null&&current.exists()&&!armed;
      boolean playing=!live&&hasAudio&&player!=null&&
        current.equals(activePlayFile)&&player.isPlaying();
      int background=live?Color.rgb(174,41,69):
        hasAudio?Color.rgb(28,126,86):Color.rgb(203,45,79);
      int border=live?Color.rgb(255,151,169):
        hasAudio?Color.rgb(124,249,181):Color.rgb(250,131,151);
      button.setText(live?"■ STOP":!hasAudio?"● REC":playing?"Ⅱ PAUSA":"▶ PLAY");
      button.setTextSize(live?18:19);button.setTextColor(Color.WHITE);
      button.setBackground(box(background,90,border,3));
      button.setContentDescription(live?"Ferma registrazione":
        armed?"Inizia la nuova take":hasAudio?playing?"Pausa":"Riproduci take":"Registra battuta");
      button.invalidate();
    }
  }
  private void startRecord(String lid,boolean provisional){
    if(recorder!=null){toast("Registrazione già in corso");return;}
    if(recordingPending){toast("Conferma oppure scarta la take precedente");return;}
    if(checkSelfPermission(Manifest.permission.RECORD_AUDIO)!=PackageManager.PERMISSION_GRANTED){
      requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO},MIC);
      toast("Autorizza il microfono e poi premi REC");return;
    }
    try{
      recordingLine=lid;recordingProvisional=provisional;
      // Pending audio stays outside takes/, so it cannot sync before user acceptance.
      File pendingDir=new File(getFilesDir(),"pending_takes");pendingDir.mkdirs();
      recordingFile=new File(pendingDir,"take_"+System.currentTimeMillis()+".m4a");
      recorder=new MediaRecorder();recorder.setAudioSource(MediaRecorder.AudioSource.MIC);
      recorder.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4);
      recorder.setAudioEncoder(MediaRecorder.AudioEncoder.AAC);
      recorder.setAudioSamplingRate(44100);recorder.setAudioEncodingBitRate(128000);
      recorder.setOutputFile(recordingFile.getAbsolutePath());recorder.prepare();recorder.start();
      deckArmedLines.remove(lid);
      deckRecordStartMs=SystemClock.elapsedRealtime();pendingPreferred=false;
      capturedPeaks.clear();ui.removeCallbacks(sampleAmplitude);ui.postDelayed(sampleAmplitude,110);
      if(recordingClock!=null){recordingClock.setBase(SystemClock.elapsedRealtime());recordingClock.start();}
      if(takeDialog!=null)takeDialog.setCancelable(false);
      renderRecorderState();
      JSONObject currentLine=MobileStore.byId(active.optJSONArray("lines"),lid);
      if(currentLine!=null)showTakeDialog(currentLine);
    }catch(Exception ex){
      ui.removeCallbacks(sampleAmplitude);
      if(recorder!=null){try{recorder.release();}catch(Exception ignored){}}
      recorder=null;if(recordingFile!=null)recordingFile.delete();
      renderRecorderState();toast("Microfono: "+ex.getMessage());
    }
  }
  private void stopRecord(){
    if(recorder==null){toast("Premi REC per iniziare");renderRecorderState();return;}
    ui.removeCallbacks(sampleAmplitude);
    boolean valid=false;
    try{
      recorder.stop();deckLastDurationMs=Math.max(0,SystemClock.elapsedRealtime()-deckRecordStartMs);
      valid=recordingFile!=null&&recordingFile.length()>256;
    }
    catch(Exception ex){toast("Registrazione non valida: "+ex.getMessage());}
    finally{recorder.release();recorder=null;renderRecorderState();}
    if(recordingClock!=null)recordingClock.stop();
    if(takeDialog!=null)takeDialog.setCancelable(true);
    if(!valid){
      if(recordingFile!=null)recordingFile.delete();recordingFile=null;
      toast("Take non registrata: riprova");return;
    }
    recordingPending=true;
    JSONObject line=MobileStore.byId(active.optJSONArray("lines"),recordingLine);
    if(line!=null)showTakeDialog(line);
  }
  private View waveformPreview(){
    final ArrayList<Integer> peaks=new ArrayList<>(capturedPeaks);
    return new View(this){
      final android.graphics.Paint paint=new android.graphics.Paint(3);
      @Override protected void onDraw(android.graphics.Canvas canvas){
        super.onDraw(canvas);int w=getWidth(),h=getHeight();
        paint.setColor(Color.rgb(176,139,239));paint.setStrokeWidth(dp(3));paint.setStrokeCap(android.graphics.Paint.Cap.ROUND);
        if(peaks.isEmpty())return;
        int count=Math.min(70,peaks.size());
        for(int i=0;i<count;i++){
          int idx=(int)((long)i*peaks.size()/count);
          double level=Math.max(0.08,Math.min(1.0,peaks.get(idx)/26000.0));
          float x=(i+.5f)*w/count;
          float amplitude=(float)(level*h*.43);
          canvas.drawLine(x,h/2f-amplitude,x,h/2f+amplitude,paint);
        }
      }
    };
  }
  private void completeReview(JSONObject line,boolean accept){
    if(!recordingPending||recordingFile==null)return;
    File pending=recordingFile;String lid=recordingLine;
    if(player!=null){try{player.stop();player.release();}catch(Exception ignored){}player=null;activePlayFile=null;}
    if(accept){
      File dest=new File(store.takeDir(pid(),lid),pending.getName());
      try{
        java.nio.file.Files.move(pending.toPath(),dest.toPath());
        if(recordingProvisional)store.setProvisional(pid(),lid,dest.getName(),true);
        if(pendingPreferred)store.setPreferred(pid(),lid,dest.getName());
        pendingPreferred=false;recordingProvisional=false;
        selectedTakeName=dest.getName();
        deckTakeSelection.put(lid,dest.getName());
        // A line edited after an earlier take stays red until a new take is confirmed.
        if(line!=null&&"rerecord".equals(MobileStore.str(line,"status"))){
          MobileStore.put(line,"status","recorded");
          MobileStore.put(active,"dirty",true);
          store.saveProject(active);
        }
        refreshDubbingOverview();
        recordingPending=false;recordingFile=null;recordingLine="";
        if(reviewDialog!=null){reviewDialog.dismiss();reviewDialog=null;}
        if(line!=null)showTakeDialog(line);
        ui.postDelayed(this::autoSync,700);
      }catch(Exception ex){toast("Impossibile confermare la take: "+ex.getMessage());}
    }else{
      if(player!=null){try{player.stop();player.release();}catch(Exception ignored){}player=null;}
      if(!pending.delete()){toast("Impossibile scartare la take");return;}
      recordingPending=false;recordingFile=null;recordingLine="";
      pendingPreferred=false;recordingProvisional=false;
      if(reviewDialog!=null){reviewDialog.dismiss();reviewDialog=null;}
      if(line!=null)showTakeDialog(line);
    }
  }
  private void showRecordReview(JSONObject line){
    LinearLayout pane=column();pane.setPadding(dp(18),dp(20),dp(18),dp(22));
    pane.setBackgroundColor(Color.BLACK);
    TextView heading=label("ASCOLTA LA TUA TAKE",13,Color.rgb(194,174,224),true);
    heading.setGravity(Gravity.CENTER);pane.addView(heading);
    TextView content=label(line==null?"":MobileStore.str(line,"text"),18,TEXT,true);
    content.setGravity(Gravity.CENTER);pane.addView(content);
    View wave=waveformPreview();
    LinearLayout.LayoutParams wl=new LinearLayout.LayoutParams(-1,dp(120));wl.setMargins(0,dp(14),0,dp(12));
    pane.addView(wave,wl);
    Button listen=btn("▶  Riascolta",Color.rgb(40,38,51),()->{if(recordingFile!=null)play(recordingFile);});
    pane.addView(listen,new LinearLayout.LayoutParams(-1,dp(52)));
    LinearLayout choices=row();choices.setGravity(Gravity.CENTER);
    Button discard=btn("✕",Color.rgb(155,44,62),()->completeReview(line,false));
    Button accept=btn("✓",Color.rgb(32,126,87),()->completeReview(line,true));
    discard.setTextSize(30);accept.setTextSize(30);
    LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(0,dp(74),1);lp.setMargins(dp(7),dp(12),dp(7),0);
    choices.addView(discard,lp);LinearLayout.LayoutParams p2=new LinearLayout.LayoutParams(0,dp(74),1);
    p2.setMargins(dp(7),dp(12),dp(7),0);choices.addView(accept,p2);
    pane.addView(choices);
    TextView hints=label("SCARTA                                        CONFERMA",11,Color.LTGRAY,false);
    hints.setGravity(Gravity.CENTER);pane.addView(hints);
    reviewDialog=new AlertDialog.Builder(this).setView(pane).create();
    reviewDialog.setCancelable(false);reviewDialog.show();
    reviewDialog.getWindow().setBackgroundDrawableResource(android.R.color.black);
    reviewDialog.getWindow().addFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
    WindowManager.LayoutParams window=reviewDialog.getWindow().getAttributes();
    window.dimAmount=1.0f;reviewDialog.getWindow().setAttributes(window);
    reviewDialog.getWindow().setLayout(-1,-2);
  }
  private void resetPlayerButton(){
    if(activePlayButton!=null){
      activePlayButton.setText("▶");
      activePlayButton.setContentDescription("Riproduci take");
    }
  }
  private void playTake(File file,Button button){
    if(file.equals(activePlayFile)&&player!=null){
      try{
        if(player.isPlaying()){player.pause();button.setText("▶");button.setContentDescription("Riprendi take");}
        else{player.start();button.setText("Ⅱ");button.setContentDescription("Metti in pausa");}
      }catch(Exception ex){toast("Riproduzione: "+ex.getMessage());}
      renderRecorderState();return;
    }
    resetPlayerButton();activePlayButton=button;
    play(file);
    if(player!=null){activePlayFile=file;button.setText("Ⅱ");button.setContentDescription("Metti in pausa");}
    renderRecorderState();
  }
  private void play(File audio){
    if(player!=null){try{player.stop();player.release();}catch(Exception ignored){}player=null;}
    resetPlayerButton();activePlayFile=null;
    try{
      player=new MediaPlayer();player.setDataSource(audio.getAbsolutePath());
      player.prepare();player.start();
      player.setOnCompletionListener(p->{
        p.release();player=null;activePlayFile=null;resetPlayerButton();renderRecorderState();
      });
    }catch(Exception ex){player=null;toast("Impossibile riprodurre: "+ex.getMessage());}
    renderRecorderState();
  }
  private void renderSync(){section("Sincronizzazione con Windows",YELLOW);note("La Wi-Fi privata sincronizza copioni, cast e take tra telefono e PC. Le modifiche offline restano locali finché non viene stabilita la connessione.");
    addButton(body,"⚙ Collega PC / codice",PURPLE,this::pairDialog);
    addButton(body,"✓ Verifica collegamento reale al PC",GREEN,()->background(()->{
      try{
        JSONObject status=sync.state();runOnUiThread(()->{
          pcOnline=true;updateConnectionDot();
          lastSync="PC raggiungibile · "+status.optJSONArray("projects").length()+" episodi disponibili";
          toast(lastSync);if(page.equals("Sincronizza"))show();
        });
      }catch(Exception ex){error(new IOException("Connessione non riuscita: "+ex.getMessage()));}
    }));
    addButton(body,"⇅ Invia e ricevi modifiche",GREEN,this::syncAll);
    addButton(body,"Esporta backup",PANEL,()->backupDocument(true));
    addButton(body,"Importa backup",PANEL,()->backupDocument(false));
    addButton(body,"↓ Importa un progetto già esistente sul PC",PANEL,this::chooseDesktopProject);
    note("Indirizzo: "+(sync.url().isEmpty()?"PC non configurato":sync.url()));note("Stato: "+(pcOnline?"PC raggiungibile":"PC non connesso"));
    long stamp=sync.lastSyncAt();
    note("Ultima sincronizzazione: "+(stamp==0?"Mai registrata":java.text.DateFormat.getDateTimeInstance().format(new Date(stamp))));
    note("Ultimo risultato: "+lastSync);
    note("Registri offline anche con PC spento. Quando riapri l’app sulla stessa Wi-Fi privata del PC, tenta automaticamente il trasferimento. Il pulsante manuale resta disponibile. Sul PC apri Maleduclasse Audio Flow e seleziona Sincronizzazione. Non usare reti pubbliche né aprire la porta verso Internet: HTTP LAN non è cifrato.");

  }
  private void pairDialog() {
    LinearLayout fields=column();
    pad(fields);
    EditText address=new EditText(this);
    address.setHint("Indirizzo PC (facoltativo)");
    address.setText(sync.url());
    fields.addView(address);
    EditText code=new EditText(this);
    code.setHint("Codice di abbinamento");
    code.setText(sync.token());
    fields.addView(code);
    new AlertDialog.Builder(this).setTitle("Abbinamento PC").setView(fields)
        .setPositiveButton("Collega",(d,w)->{
          String key=code.getText().toString().trim();
          String manual=address.getText().toString().trim().replaceAll("/+$","");
          if(key.length()<16){toast("Inserisci il codice mostrato nella schermata Sincronizzazione del PC.");return;}
          background(()->{
            try {
              sync.setup(manual.isEmpty()?sync.discover(key):manual,key);
              sync.state();
              runOnUiThread(()->{pcOnline=true;updateConnectionDot();show();syncAll();});
            } catch(Exception ex){error(ex);}
          });
        }).setNegativeButton("Annulla",null).show();
  }
  private void background(Runnable run){new Thread(run,"maf-mobile-sync").start();}
  private void error(Exception ex){runOnUiThread(()->{pcOnline=false;updateConnectionDot();lastSync=ex.getMessage();toast("Operazione interrotta: "+ex.getMessage());if(page.equals("Sincronizza"))show();});}
  private void syncAll(){if(syncBusy){toast("Sincronizzazione già in corso");return;}syncBusy=true;lastSync="Invio in corso...";toast(lastSync);background(()->{try{MobileSync.Result result=sync.synchronizeAll();runOnUiThread(()->{syncBusy=false;pcOnline=true;updateConnectionDot();
      lastSync="Completata: "+result.message();cast=store.cast();if(active!=null)active=store.project(pid());show();toast(lastSync);});}catch(Exception ex){syncBusy=false;error(ex);}});}
  private void chooseDesktopProject(){background(()->{try{JSONObject state=sync.state();JSONArray projects=state.getJSONArray("projects");String[] choices=new String[projects.length()];String[] ids=new String[choices.length];for(int i=0;i<projects.length();i++){JSONObject p=projects.getJSONObject(i);ids[i]=p.getString("id");choices[i]=p.getString("title");}
    runOnUiThread(()->new AlertDialog.Builder(this).setTitle("Importa episodio dal PC").setItems(choices,(d,which)->background(()->{try{JSONObject full=sync.download(ids[which]);runOnUiThread(()->{try{store.importFromPC(full);cast=store.cast();setProject(store.project(ids[which]));toast("Progetto importato sul telefono");}catch(Exception ex){toast(ex.getMessage());}});}catch(Exception ex){error(ex);}})).setNegativeButton("Annulla",null).show());
    }catch(Exception ex){error(ex);}});}
  @Override protected void onActivityResult(int request,int result,Intent intent){super.onActivityResult(request,result,intent);if(result!=RESULT_OK||intent==null)return;try{
    if(request==IMPORT_BACKUP||request==EXPORT_BACKUP) {
      android.net.Uri uri=intent.getData();
      if(syncBusy)throw new IOException("Attendi il completamento della sincronizzazione");
      syncBusy=true;
      background(()->{
        try {
          File avatars=new File(getFilesDir(),"avatars");
          final String message;
          if(request==IMPORT_BACKUP) {
            try(InputStream input=getContentResolver().openInputStream(uri)) {
              message="Progetti importati: "+ProjectBackup.restore(store,avatars,getCacheDir(),input);
            }
          } else {
            try(OutputStream output=getContentResolver().openOutputStream(uri,"wt")) {
              ProjectBackup.export(store,avatars,output);
            }
            message="Backup esportato";
          }
          runOnUiThread(()->{syncBusy=false;cast=store.cast();show();toast(message);});
        } catch(Exception ex) {
          runOnUiThread(()->{syncBusy=false;toast("Backup: "+ex.getMessage());});
        }
      });
    } else if(request==IMPORT_CAST||request==EXPORT_CAST) {
      android.net.Uri uri=intent.getData();
      if(syncBusy)throw new IOException("Attendi il completamento della sincronizzazione");
      syncBusy=true;
      background(()->{
        try {
          if(request==IMPORT_CAST) {
            try(InputStream input=getContentResolver().openInputStream(uri)) {
              CastBackup.restore(store,new File(getFilesDir(),"avatars"),input);
            }
          } else {
            try(OutputStream output=getContentResolver().openOutputStream(uri,"wt")) {
              CastBackup.export(store,new File(getFilesDir(),"avatars"),output);
            }
          }
          runOnUiThread(()->{
            syncBusy=false;
            cast=store.cast();
            show();
            toast(request==IMPORT_CAST?"Cast importato":"Cast esportato");
          });
        } catch(Exception ex) {
          runOnUiThread(()->{syncBusy=false;toast("Backup cast: "+ex.getMessage());});
        }
      });
    } else if(request==IMPORT_SCRIPT&&editor!=null) {
      String script=readScriptDocument(intent.getData());
      new AlertDialog.Builder(this).setTitle("Importa sceneggiatura")
          .setMessage("Il testo viene caricato nella bozza. Salva per applicarlo.")
          .setPositiveButton("Importa",(dialog,which)->{if(editor!=null)editor.setText(script);})
          .setNegativeButton("Annulla",null).show();
    } else if(request==EXPORT_SCRIPT&&editor!=null) {
      try(OutputStream output=getContentResolver().openOutputStream(intent.getData(),"wt")) {
        if(output==null)throw new IOException("File non scrivibile");
        output.write(editor.getText().toString().getBytes(StandardCharsets.UTF_8));
      }
      toast("Sceneggiatura esportata");
    } else if(request==IMPORT_AVATAR&&!avatarTarget.isEmpty()){
      File dest=avatarFile(avatarTarget);dest.getParentFile().mkdirs();
      android.graphics.Bitmap bitmap=null;
      try(InputStream in=getContentResolver().openInputStream(intent.getData())){
        bitmap=android.graphics.BitmapFactory.decodeStream(in);
      }
      if(bitmap==null)throw new IOException("Immagine non valida");
      int w=bitmap.getWidth(),h=bitmap.getHeight();
      if(w>640||h>640){float scale=Math.min(640f/w,640f/h);
        bitmap=android.graphics.Bitmap.createScaledBitmap(bitmap,Math.max(1,(int)(w*scale)),Math.max(1,(int)(h*scale)),true);
      }
      try(FileOutputStream out=new FileOutputStream(dest)){
        if(!bitmap.compress(android.graphics.Bitmap.CompressFormat.JPEG,90,out))throw new IOException("Salvataggio immagine non riuscito");
      }
      avatarTarget="";show();toast("Icona salvata; sarà sincronizzata con il PC");
    }
    else if(request==IMPORT_WORD){if(editor==null)return;try(InputStream input=getContentResolver().openInputStream(intent.getData())){String imported=MobileStore.docxText(input);editor.getText().insert(editor.getSelectionStart(),imported);toast("Word importato. Controlla i tag e salva.");}}
    else if(request==DICTATE){ArrayList<String> results=intent.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);if(editor!=null&&results!=null&&!results.isEmpty())editor.getText().insert(Math.max(0,editor.getSelectionStart()),results.get(0));}
    else if(request==IMPORT_TAKE&&active!=null&&
      (!importTakeTargetLine.isEmpty()||!selectedLine.isEmpty())){
      String lid=importTakeTargetLine.isEmpty()?selectedLine:importTakeTargetLine;
      importTakeTargetLine="";String extension=".m4a";String name="take_import_"+System.currentTimeMillis();String type=getContentResolver().getType(intent.getData());
      if(type!=null){if(type.contains("wav"))extension=".wav";else if(type.contains("mpeg"))extension=".mp3";else if(type.contains("ogg"))extension=".ogg";else if(type.contains("flac"))extension=".flac";else if(type.contains("aac"))extension=".aac";}
      File destination=new File(store.takeDir(pid(),lid),name+extension);try(InputStream in=getContentResolver().openInputStream(intent.getData());FileOutputStream out=new FileOutputStream(destination)){byte[] b=new byte[16384];int n;while((n=in.read(b))!=-1)out.write(b,0,n);}JSONObject line=MobileStore.byId(active.optJSONArray("lines"),lid);selectedTakeName=destination.getName();
      if(page.equals("Doppiaggio"))show();else if(line!=null)showTakeDialog(line);
      toast("Take importata");
    }
    else if(request==IMPORT_EPISODE){ /* reserved for migration */ }
    }catch(Exception ex){toast("File: "+ex.getMessage());}}
  @Override public void onBackPressed(){if(recorder!=null){confirm("Registrazione in corso","Fermare e salvare la registrazione prima di uscire?","Stop e salva",this::stopRecord);return;}if(!page.equals("Progetti")){openPage("Progetti");return;}super.onBackPressed();}
  @Override protected void onDestroy(){stopDictation();if(recorder!=null){try{recorder.stop();}catch(Exception ignored){}recorder.release();}if(player!=null)player.release();dismissSuggestions();super.onDestroy();}
}