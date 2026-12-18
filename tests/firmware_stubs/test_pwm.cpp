#include <cassert>
#include <cstring>
#include "trial_engine.h"

unsigned duty, writes;
bool valve, failWrite;
bool pump(uint16_t value) {
    ++writes;
    if (failWrite && value) return false;
    duty=value;
    return true;
}
void route(bool value) { valve=value; }

int main() {
    Dataset::Engine engine({pump,route});
    engine.initialize(true,"boot");
    strcpy(engine.beginTicket,"ticket");
    auto cmd=[&](const char* line, uint64_t now, bool sensors=true) {
        return engine.command(Dataset::parseRequest(line),now,sensors);
    };
    assert(!cmd("@1 boot session SET_PWM 70",0).accepted && duty==0);
    assert(cmd("@1 boot session BEGIN ticket",1).accepted && duty==818 && valve);
    assert(!cmd("@2 boot session SET_PWM 0",2).accepted);
    assert(!cmd("@3 boot session SET_PWM 71",3).accepted);
    assert(!cmd("@4 boot session SET_PWM 70.0",4).accepted);
    assert(!cmd("@5 boot session SET_PWM 70",5,false).accepted);
    engine.scanBarrier=50;
    auto applied=cmd("@6 boot session SET_PWM 70",6);
    assert(applied.accepted && applied.context.pwmRevision==1 && applied.barrier==50);
    assert(duty==716 && valve && engine.state.epoch==1);
    auto count=writes;
    assert(cmd("@6 boot session SET_PWM 70",7).applied==6 && writes==count);
    assert(!cmd("@6 boot session SET_PWM 80",8).accepted && duty==716);
    assert(!cmd("@7 boot session START test",9).accepted);
    assert(cmd("@8 boot session PING",14000).accepted);
    engine.tick(28000);
    assert(duty==716);
    assert(cmd("@9 boot session SET_PWM 80",28001).accepted);
    assert(cmd("@10 boot session START test",28002).accepted);
    assert(!cmd("@11 boot session SET_PWM 70",28003).accepted && duty==818);
    engine.tick(29000);
    assert(duty==0 && !valve && engine.latched);

    Dataset::Engine fault({pump,route});
    fault.initialize(true,"boot");
    strcpy(fault.beginTicket,"ticket");
    auto command=[&](const char* line,unsigned now) {
        return fault.command(Dataset::parseRequest(line),now,true);
    };
    assert(command("@1 boot s BEGIN ticket",0).accepted);
    failWrite=true;
    assert(!command("@2 boot s SET_PWM 70",1).accepted);
    assert(duty==0 && !valve && fault.latched);
    assert(command("@1 boot s OFF",2).accepted && duty==0);
}
