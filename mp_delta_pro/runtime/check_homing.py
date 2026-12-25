"""Exercise the installed Klippy G28 path entirely offline, without an MCU."""
from types import SimpleNamespace
from unittest.mock import Mock, call

from extras import homing


class CommandError(Exception):
    pass


class DeltaKinematics:
    def __init__(self, offsets):
        self.rails = []
        self.steppers = []
        self.calc_position = Mock(return_value=[0., 0., 338.825])
        info = SimpleNamespace(speed=5., second_homing_speed=2.,
                               retract_speed=5., retract_dist=3.)
        for i, axis in enumerate('abc'):
            name = 'stepper_' + axis
            motor = Mock()
            motor.get_name.return_value = name
            motor.get_step_dist.return_value = 1. / 640
            motor.get_commanded_position.return_value = 580.
            motor.calc_position_from_coord.side_effect = lambda xyz: xyz[2]
            # HomingMove reads the MCU before and after each pass. A hit
            # timestamp determines the simulated historical step count.
            motor.get_mcu_position.side_effect = [0, 200000, 198080, 200000]
            motor.get_past_mcu_position.side_effect = [
                200000 - row[i] for row in offsets]
            self.steppers.append(motor)
            endstop = Mock(spec=['get_steppers', 'home_start', 'home_wait'])
            endstop.get_steppers.return_value = [motor]
            endstop.home_wait.return_value = 75.
            rail = Mock()
            rail.get_homing_info.return_value = info
            rail.get_endstops.return_value = [(endstop, name)]
            self.rails.append(rail)

    def home(self, state):
        state.home_rails(self.rails, [0., 0., -370., None],
                         [0., 0., 338.825, None])

    def get_steppers(self):
        return self.steppers


class OtherKinematics(DeltaKinematics):
    pass


ZERO = (0, 0, 0)


def run(first=ZERO, second=ZERO, reject=None, passes=2, kin_cls=DeltaKinematics):
    kin = kin_cls((first, second))
    printer = Mock(command_error=CommandError)
    head, motors = Mock(), Mock()
    head.get_kinematics.return_value = kin
    head.get_position.return_value = [0., 0., 0., 0.]
    printer.is_shutdown.return_value = False
    printer.lookup_object.side_effect = {
        'toolhead': head, 'stepper_enable': motors, 'gcode': Mock()
    }.__getitem__
    config = Mock()
    config.get_printer.return_value = printer
    cmd = homing.PrinterHoming(config)
    try:
        cmd.cmd_G28({})
    except CommandError as exc:
        assert reject and reject in str(exc) and 'G28 gestoppt' in str(exc), exc
        motors.motor_off.assert_called_once_with()
        kin.calc_position.assert_not_called()
        assert not any(c.args[0] == 'homing:home_axes'
                       for c in printer.send_event.call_args_list)
    else:
        assert reject is None, (first, second, 'G28 should have stopped')
        motors.motor_off.assert_not_called()
        assert printer.send_event.call_args_list[-1].args[0] == 'homing:home_axes'
    assert [c.args[1] for c in head.drip_move.call_args_list] == [5., 2.][:passes]
    assert head.move.call_args_list == (
        [] if passes == 1 else [call([0., 0., 335.825, 0.], 5.)])
    assert sum(c.args[0] == 'homing:homing_move_end'
               for c in printer.send_event.call_args_list) == passes


if __name__ == '__main__':
    # One 32-bit cycle of the STM32F407, 5 mm/s and 640 steps/mm.
    wrap = round(2**32 / 168000000 * 5 * 640)
    assert wrap == 81809
    run(first=(0, -wrap, 0), reject='stepper_b', passes=1)
    for i, axis in enumerate('abc'):
        for n in (-wrap, -321, 321, wrap):
            offsets = tuple(n if j == i else 0 for j in range(3))
            run(first=offsets, reject='stepper_' + axis, passes=1)
            run(second=offsets, reject='stepper_' + axis)
    run()
    run(first=(320, -320, 1), second=(-1, 0, 1))
    run(first=(0, -wrap, 0), kin_cls=OtherKinematics)
    print('Delta G28 guard: offline regression checks passed')
