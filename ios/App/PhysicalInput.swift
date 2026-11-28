import Foundation
import GameController

// Only observed while an active viewer is in the foreground. Neutralize on
// device changes; never replay a held controller state after arming.
final class PhysicalInput {
    private weak var keyboard:GCKeyboard?
    private weak var controller:GCController?
    private var timer:Timer?
    private let state:TouchState
    private let pad:Bool
    init(state:TouchState,pad:Bool){self.state=state;self.pad=pad}
    func start(){
        timer=Timer.scheduledTimer(withTimeInterval:1.0/60,repeats:true){[weak self] _ in self?.sample()}
        sample()
    }
    private func sample(){
        let k=GCKeyboard.coalesced
        if keyboard !== k{
            keyboard?.keyboardInput?.keyChangedHandler=nil
            state.release();keyboard=k
            k?.keyboardInput?.keyChangedHandler={[weak self] _,_,code,pressed in
                guard let self else{return}
                if code.rawValue==41{self.state.release();return}
                self.state.key(hid:code.rawValue,pressed:pressed)
            }
        }
        guard pad else{return}
        let c=GCController.controllers().first(where:{$0.extendedGamepad != nil})
        if controller !== c{state.release();controller=c}
        guard let g=c?.extendedGamepad else{return}
        var buttons:UInt16=0
        let pairs:[(GCControllerButtonInput,UInt16)]=[(g.dpad.up,1),(g.dpad.down,2),(g.dpad.left,4),(g.dpad.right,8),(g.buttonMenu,16),(g.leftShoulder,256),(g.rightShoulder,512),(g.buttonA,4096),(g.buttonB,8192),(g.buttonX,16384),(g.buttonY,32768)]
        for (b,m) in pairs where b.isPressed{buttons |= m}
        if g.buttonOptions?.isPressed==true{buttons |= 32}
        if g.leftThumbstickButton?.isPressed==true{buttons |= 64}
        if g.rightThumbstickButton?.isPressed==true{buttons |= 128}
        state.controller(TouchState.gamepad(buttons:buttons,lt:g.leftTrigger.value,rt:g.rightTrigger.value,lx:g.leftThumbstick.xAxis.value,ly:g.leftThumbstick.yAxis.value,rx:g.rightThumbstick.xAxis.value,ry:g.rightThumbstick.yAxis.value))
    }
    func stop(){timer?.invalidate();timer=nil;keyboard?.keyboardInput?.keyChangedHandler=nil;keyboard=nil;controller=nil;state.release()}
    deinit{stop()}
}
