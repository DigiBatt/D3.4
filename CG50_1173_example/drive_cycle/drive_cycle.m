function drive_cycle(fmu, schedule, out, laps)
% A small electric car on the EPA urban driving schedule, with the cell as an FMU in power mode.
%   drive_cycle('results/cg50-1173.fmu', 'drive_cycle/uddscol.txt', 'results/drive_cycle.csv', 5)
% The car is a stand-in for a powertrain model and not a model of a real vehicle. Its numbers are in CAR below.
% The log has one row per second: time, speed, power asked of one cell, and the outputs of the FMU.
CAR = struct('mass_kg', 1700, 'drag_area_m2', 0.62, 'rolling', 0.009, 'drive_efficiency', 0.90, ...
             'regeneration', 0.65, 'auxiliary_w', 300, 'cells_in_series', 96, 'cells_in_parallel', 24);
if nargin < 4, laps = 5; end
fmu = char(java.io.File(fmu).getCanonicalPath()); schedule = char(java.io.File(schedule).getCanonicalPath());
out = char(java.io.File(out).getAbsolutePath());
data = readmatrix(schedule, 'NumHeaderLines', 2, 'FileType', 'text');
one = data(:, 2) * 0.44704;                                    % mph to m/s
speed = repmat(one(1:end - 1), laps, 1); speed(end + 1) = one(end);
time = (0:numel(speed) - 1)';
accel = [diff(speed); 0];                                      % the speed of the next second is reached in one second
assignin('base', 'drive', [time speed accel]);

work = tempname; mkdir(work); old = cd(work); restore = onCleanup(@() cd(old));
unzip(fmu, 'unpacked');
file = fullfile('unpacked', 'modelDescription.xml'); text = fileread(file);
text = regexprep(text, '(<DefaultExperiment[^>]*stepSize=")[^"]*"', '$10.1"');  % the block takes its step from here
handle = fopen(file, 'w', 'n', 'UTF-8'); fwrite(handle, text, 'char'); fclose(handle);
zip('cell.zip', '*', 'unpacked'); movefile('cell.zip', 'cell.fmu');

model = 'drive_cycle_model'; new_system(model); close = onCleanup(@() bdclose(model));
add_block('simulink/Sources/From Workspace', [model '/Drive'], 'VariableName', 'drive', 'Interpolate', 'off', ...
          'SampleTime', '1', 'OutputAfterFinalValue', 'Holding final value');
% Power at the wheels, then of the pack with losses and the auxiliary load, then of one cell in kW.
% Positive charges the cell, as for the FMU.
cells = CAR.cells_in_series * CAR.cells_in_parallel;
wheels = sprintf('(%g*u(2) + 0.5*1.2*%g*u(1)^2 + %g*9.81*%g*(u(1)>0.1))*u(1)', CAR.mass_kg, CAR.drag_area_m2, CAR.mass_kg, CAR.rolling);
expression = sprintf('-((%s>0)*%s/%g + (%s<=0)*%s*%g + %g)/%g/1000', wheels, wheels, CAR.drive_efficiency, ...
                     wheels, wheels, CAR.regeneration, CAR.auxiliary_w, cells);
add_block('simulink/User-Defined Functions/Fcn', [model '/Car'], 'Expr', expression);
add_block('simulink_extras/FMU Import/FMU', [model '/Cell'], 'FMUName', 'cell.fmu');
set_param([model '/Cell'], 'SET_START_SOC_pc', '90');
add_block('simulink/Sources/Constant', [model '/Zero'], 'Value', '0');
add_block('simulink/Sources/Constant', [model '/Power mode'], 'Value', '1');
add_block('simulink/Signal Routing/Demux', [model '/Split'], 'Outputs', '2');
add_line(model, 'Drive/1', 'Car/1'); add_line(model, 'Drive/1', 'Split/1');
add_line(model, 'Zero/1', 'Cell/1'); add_line(model, 'Car/1', 'Cell/2'); add_line(model, 'Power mode/1', 'Cell/3');
add_block('simulink/Sinks/Terminator', [model '/Unused']); add_line(model, 'Split/2', 'Unused/1');
logged = {'Speed', 'Split/1'; 'Asked', 'Car/1'};
names = {'Voltage', 'Current', 'Power', 'Charge', 'OCV', 'R0', 'Limits'};
for k = 1:numel(names), logged(end + 1, :) = {names{k}, sprintf('Cell/%d', k)}; end %#ok<AGROW>
for k = 1:size(logged, 1)
    add_block('simulink/Sinks/To Workspace', [model '/' logged{k, 1}], 'VariableName', lower(logged{k, 1}), 'SaveFormat', 'Array', 'SampleTime', '1');
    add_line(model, logged{k, 2}, [logged{k, 1} '/1']);
end
ports = get_param([model '/Cell'], 'Ports');
for k = numel(names) + 1:ports(2)
    block = sprintf('%s/End%d', model, k); add_block('simulink/Sinks/Terminator', block); add_line(model, sprintf('Cell/%d', k), sprintf('End%d/1', k));
end
result = sim(model, 'StopTime', num2str(time(end)), 'SolverType', 'Fixed-step', 'Solver', 'FixedStepDiscrete', 'FixedStep', '0.1');
table = [time, result.speed, 1000 * result.asked, result.voltage, result.current, result.power, result.charge, result.limits];
handle = fopen(out, 'w');
fprintf(handle, 'test_time_second,speed_metre_per_second,asked_power_watt,voltage_volt,current_ampere,power_watt,state_of_charge_percent,within_limits\n');
fprintf(handle, '%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g\n', table');
fclose(handle);
car = fopen(strrep(out, '.csv', '.car.json'), 'w'); fprintf(car, '%s\n', jsonencode(CAR)); fclose(car);
fprintf('Simulink %s: %d laps, %.1f km, %d s; cell %.3f to %.3f V, %.1f to %.1f %%, %.2f to %.2f A, within limits %d\n', ...
        version('-release'), laps, trapz(time, speed) / 1000, time(end), min(result.voltage), max(result.voltage), ...
        min(result.charge), max(result.charge), min(result.current), max(result.current), all(result.limits == 1));
end
