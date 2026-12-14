function check_simulink(fmu, folder)
% Run the FMU in Simulink and compare it with the expected values that check_fmu.py --profiles wrote.
%   check_simulink('results/cg50-1173.fmu', 'results/simulink')
% Three cases: a current that changes between charge and discharge, a power, and a load that follows the voltage of
% the cell through a lag, solved with a variable step.
fmu = char(java.io.File(fmu).getCanonicalPath()); folder = char(java.io.File(folder).getCanonicalPath());
work = tempname; mkdir(work); copyfile(fmu, fullfile(work, 'cell.fmu')); old = cd(work); restore = onCleanup(@() cd(old));
fprintf('Simulink %s\n', version('-release'));
failed = 0;
failed = failed + run_case('current', fullfile(folder, 'current.csv'), 1);
failed = failed + run_case('power', fullfile(folder, 'power.csv'), 1);
failed = failed + run_case('loop', fullfile(folder, 'loop.csv'), 0.1);
assert(failed == 0, '%d of 3 cases failed', failed);
end

function bad = run_case(kind, file, step)
data = readmatrix(file); model = ['fmu_' kind]; cell = [model '/Cell'];
new_system(model); close = onCleanup(@() bdclose(model));
add_block('simulink_extras/FMU Import/FMU', cell, 'FMUName', with_step(kind, step));
set_param(cell, 'SET_START_SOC_pc', '60');
add_block('simulink/Sources/Constant', [model '/Switch'], 'Value', num2str(strcmp(kind, 'power')));
add_block('simulink/Sources/Constant', [model '/Zero'], 'Value', '0');
add_line(model, 'Switch/1', 'Cell/3');
if strcmp(kind, 'loop')
    % Current = -voltage / 1.2 Ohm, through a lag of 5 s that starts at zero.
    add_block('simulink/Math Operations/Gain', [model '/Load'], 'Gain', '-1/1.2');
    add_block('simulink/Continuous/Transfer Fcn', [model '/Lag'], 'Numerator', '1', 'Denominator', '[5 1]');
    add_line(model, 'Cell/1', 'Load/1'); add_line(model, 'Load/1', 'Lag/1'); add_block('simulink/Discrete/Zero-Order Hold', [model '/Hold'], 'SampleTime', num2str(step));
    add_line(model, 'Lag/1', 'Hold/1'); add_line(model, 'Hold/1', 'Cell/1'); add_line(model, 'Zero/1', 'Cell/2');
    solver = {'SolverType', 'Variable-step', 'Solver', 'ode45', 'RelTol', '1e-8', 'AbsTol', '1e-10'};
else
    assignin('base', 'given', data(:, 1:2));
    add_block('simulink/Sources/From Workspace', [model '/Given'], 'VariableName', 'given', 'Interpolate', 'off', 'SampleTime', num2str(step), 'OutputAfterFinalValue', 'Holding final value');
    used = 1 + strcmp(kind, 'power');
    add_line(model, 'Given/1', sprintf('Cell/%d', used)); add_line(model, 'Zero/1', sprintf('Cell/%d', 3 - used));
    solver = {'SolverType', 'Fixed-step', 'Solver', 'FixedStepDiscrete', 'FixedStep', num2str(step)};
end
for out = {'Voltage', 1; 'Charge', 4}'
    add_block('simulink/Sinks/To Workspace', [model '/' out{1}], 'VariableName', lower(out{1}), 'SaveFormat', 'Array', 'SampleTime', num2str(step));
    add_line(model, sprintf('Cell/%d', out{2}), [out{1} '/1']);
end
ports = get_param(cell, 'Ports');
for k = setdiff(1:ports(2), [1 4])
    block = sprintf('%s/End%d', model, k); add_block('simulink/Sinks/Terminator', block); add_line(model, sprintf('Cell/%d', k), sprintf('End%d/1', k));
end
result = sim(model, 'StopTime', num2str(data(end, 1)), solver{:});
n = size(data, 1); column = size(data, 2) - 1;
assert(numel(result.voltage) == n, '%s: %d values instead of %d', kind, numel(result.voltage), n);
% The first value is left out: an importing tool may show the output before it has read the input.
volts = max(abs(result.voltage(2:end) - data(2:end, column))); percent = max(abs(result.charge(2:end) - data(2:end, column + 1)));
span = max(data(:, column)) - min(data(:, column));
bad = ~(volts < 2e-4 && percent < 2e-3);
text = {'ok  ', 'FAIL'};
fprintf('%s %s: %d steps of %g s over %.2f V, largest difference %.4f mV and %.5f %% state of charge\n', text{1 + bad}, kind, n - 1, step, span, 1e3 * volts, percent);
end

function name = with_step(kind, step)
% A copy of the FMU whose default step is the one wanted. The block takes its communication step from there.
folder = ['unpacked_' kind]; name = ['cell_' kind '.fmu'];
unzip('cell.fmu', folder);
file = fullfile(folder, 'modelDescription.xml'); text = fileread(file);
changed = regexprep(text, '(<DefaultExperiment[^>]*stepSize=")[^"]*"', ['$1' num2str(step) '"']);
assert(contains(changed, ['stepSize="' num2str(step) '"']), 'the model description states no step size');
handle = fopen(file, 'w', 'n', 'UTF-8'); fwrite(handle, changed, 'char'); fclose(handle);
zip([name '.zip'], '*', folder); movefile([name '.zip'], name);
end
