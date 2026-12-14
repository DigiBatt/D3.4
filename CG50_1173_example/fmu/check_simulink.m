function check_simulink(fmu, profile)
% Run the FMU in Simulink on a current profile and compare the voltage with the one FMPy gave.
%   check_simulink('cg50-1173.fmu', 'profile.csv')     columns: time in s, current in A, voltage in V
data = readmatrix(profile);
[folder, name, ending] = fileparts(fmu);
work = tempname; mkdir(work); copyfile(fmu, fullfile(work, 'cell.fmu')); old = cd(work); restore = onCleanup(@() cd(old));
model = 'fmu_check'; new_system(model);
add_block('simulink_extras/FMU Import/FMU', [model '/Cell'], 'FMUName', 'cell.fmu');
ports = get_param([model '/Cell'], 'Ports');
fprintf('%s%s: %d inputs, %d outputs\n', name, ending, ports(1), ports(2));
assignin('base', 'current', [data(:,1), data(:,2)]);
add_block('simulink/Sources/From Workspace', [model '/Current'], 'VariableName', 'current', 'Interpolate', 'off', 'SampleTime', '1', 'OutputAfterFinalValue', 'Holding final value');
add_block('simulink/Sources/Constant', [model '/Zero'], 'Value', '0');
add_line(model, 'Current/1', 'Cell/1'); add_line(model, 'Zero/1', 'Cell/2'); add_line(model, 'Zero/1', 'Cell/3');
add_block('simulink/Sinks/To Workspace', [model '/Voltage'], 'VariableName', 'voltage', 'SaveFormat', 'Array', 'SampleTime', '1');
add_line(model, 'Cell/1', 'Voltage/1');
for k = 2:ports(2)
    block = sprintf('%s/End%d', model, k); add_block('simulink/Sinks/Terminator', block); add_line(model, sprintf('Cell/%d', k), sprintf('End%d/1', k));
end
result = sim(model, 'StopTime', num2str(data(end,1)), 'SolverType', 'Fixed-step', 'Solver', 'FixedStepDiscrete', 'FixedStep', '1');
voltage = result.voltage; n = min(numel(voltage), size(data, 1));
best = inf;
for shift = 0:1   % Simulink shows the output at the start of a step, FMPy at its end
    difference = max(abs(voltage(1+shift:n) - data(1:n-shift, 3))); if difference < best, best = difference; used = shift; end
end
fprintf('Simulink %s: %d steps, largest difference to FMPy %.4f mV (shift %d)\n', version('-release'), n, 1e3 * best, used);
bdclose(model);
assert(1e3 * best < 1, 'the voltages differ');
end
