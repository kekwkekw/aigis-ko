#include "core/auto_translate.hpp"
#include "core/auto_rebase_textures.hpp"
#include "core/translation_core.hpp"
#include "core/tag_parser.hpp"
#include "core/logger.hpp"
#include <algorithm>
#include "diagnostics/healthcheck.hpp"
#include <iostream>
#include <chrono>
#include <filesystem>
#include <fstream>
using namespace aigiskr::core;
using namespace std::chrono;
using namespace std::filesystem;
// Run in an isolated scratch directory. Pass the unpacked package root.
int wmain(int argc, wchar_t** argv) {
 if (argc != 2) return 2;
 auto root=absolute(argv[1]); auto s=root/"scripts"/"AigisKR";auto data=s/"data";
 auto bench=[](auto work,int n){auto t=steady_clock::now();for(int i=0;i<n;++i)work();return duration<double,std::milli>(steady_clock::now()-t).count()/n;};
 std::string reason;
 aigiskr::diagnostics::HealthcheckReport hr;
 auto arc=(root/"TT"/"texture_manifest_r2.json").string(),status=(root/"TT"/"tt_profile_status.json").string();
 std::cout<<"health_ms="<<bench([&]{aigiskr::diagnostics::EvaluateTextureHealth(hr,arc,status,false);},25)<<"\n";
 std::vector<double> times;
 for(int i=0;i<40;i++)times.push_back(bench([&]{aigiskr::diagnostics::EvaluateTextureHealth(hr,arc,status,true);},1));
 std::sort(times.begin(),times.end());
 std::cout<<"fresh_ms n=40 min="<<times[0]<<" p50="<<times[19]<<" p95="<<times[37]<<" max="<<times[39]<<"\n";
 if (!hr.texture.manifestPresent || hr.textureManifestSha256.empty()) return 4;
 TranslationCore core;
 if(!core.LoadFromJsonFile((data/"translations.json").wstring(),&reason)||!core.LoadTemplatesFromJsonFile((data/"templates.json").wstring(),&reason)||!core.LoadOverlayFromJsonFile((data/"notices.json").wstring(),&reason))return 5;
 std::cout<<"lookup_100k_ms="<<bench([&]{for(int i=0;i<100000;i++)core.Translate("12345","Startup");},3)<<"\n";
 std::cout<<"overlay_failure="<<(!core.LoadOverlayFromJsonBytes(R"({"exact":{"拒否例":"거부 예시"},"exact_context":0})",&reason))<<" persisted="<<(core.Translate("拒否例").text=="거부 예시")<<"\n";
 AutoTranslateConfig cfg;cfg.enabled=true;cfg.hdTransHostPath=(s/"bin"/"AigisKR.HdTransHost.exe").wstring();cfg.bundledHdTransPath=(s/"hdtrans").wstring();cfg.knowledgeDir=(data/"knowledge").wstring();cfg.cacheEnabled=false;
 std::cout<<"reversed_style_accepted="<<ValidateTagPreservation("%c[ff0000]攻撃%c[ffffff]","%c[ffffff]공격%c[ff0000]").valid<<" reversed_args_accepted="<<ValidateTagPreservation("%s %d","%d %s").valid<<"\n";
 cfg.translateStory=false;
 std::cout<<"story_disabled_writer_accepted="<<EvaluateAutoTranslateCandidate("台詞です",0x26a9bc,IsStoryWriter(0x26a9bc,0x26a9bc)?"Story":"UI",cfg,nullptr).accepted<<"\n";
 cfg.translateStory=true;
 std::string out;
 AutoTranslateManager m;m.Initialize(cfg);
 auto start=steady_clock::now();
 std::vector<std::string> input={"エフトラ","戦闘準備を整えましょう。","%c[ff0000]攻撃力%c[ffffff]が上昇します。","敵を倒してください。","一行目です。\n二行目です。"};
 for(int i=0;i<60;i++)input.push_back("残り"+std::to_string(i)+"秒で戦闘が終了します。");
 for(auto& v:input)m.LookupCacheOrQueue(v,0,"Startup",out);
 std::cout<<"submit_ms="<<duration<double,std::milli>(steady_clock::now()-start).count()<<"\n";
 bool idle=m.WaitForIdleForTesting(20000);auto stats=m.GetStats();
 std::cout<<"first_async_ms="<<(stats.firstCompletedUs-stats.firstQueuedUs)/1000.0<<" local="<<stats.klExactHits<<" "<< "idle="<<idle<<" jobs="<<stats.jobsCompleted<<" failed="<<stats.jobsFailed<<" init_ms="<<stats.initMs<<" elapsed_ms="<<duration<double,std::milli>(steady_clock::now()-start).count()<<" ipc="<<stats.ipcRequests<<" revision="<<m.CompletionRevision()<<"\n";
 for(int i=0;i<5;i++){out.clear();m.LookupCompleted(input[i],out);std::cout<<input[i]<<" => "<<out<<"\n";}
 m.Shutdown();
 if (!idle || stats.jobsFailed || stats.jobsCompleted!=64 || stats.klExactHits!=1 ||
     stats.renderThreadBackendCalls || stats.renderThreadHostIpcCalls) return 6;
 cfg.hdTransHostPath=L"missing.exe";m.Initialize(cfg);out.clear();
 std::cout<<"known_term_no_host="<<int(m.LookupCacheOrQueue("エフトラ",0,"Startup",out))<<" knowledge_exact_entries="<<m.GetStats().knowledgeExactOverrides<<"\n";m.Shutdown();
 if (out!="에프토라") return 7;
 if (exists("fixture.jsonl")) return 8;
 cfg.cacheEnabled=true;cfg.cacheFile=L"fixture.jsonl";std::ofstream("fixture.jsonl")<<"{\"src\":\"エフトラ\",\"dst\":\"구버전\",\"kl_ver\":\"old\"}\n";
 m.Initialize(cfg);out.clear();m.LookupCacheOrQueue("エフトラ",0,"Startup",out);std::cout<<"old_cache_result="<<out<<"\n";m.Shutdown();
 return out=="에프토라" ? 0 : 9;
}
