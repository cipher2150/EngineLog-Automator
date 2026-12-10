% TEST_PARITY  Compare the MATLAB/Octave implementations with golden CSVs written by
% scripts/make_golden.py (the Python implementation). Run from this folder:
%   octave --no-gui --eval "test_parity"      or      matlab -batch test_parity
x = csvread(fullfile('golden', 'signal.csv'), 1, 0);

h = csvread(fullfile('golden', 'hampel.csv'), 1, 0);
[y, o] = hampel_filter(x, 7, 6);
assert(max(abs(y - h(:, 1))) < 1e-9, 'hampel values differ');
assert(isequal(o, logical(h(:, 2))), 'hampel outlier flags differ');
fprintf('PASS hampel_filter (%d outliers)\n', sum(o));

ev = csvread(fullfile('golden', 'events.csv'), 1, 0);
[s, e] = detect_threshold_events(x, 5, 3, true, 5, 3);
assert(isequal([s - 1, e], ev), 'threshold events differ');
fprintf('PASS detect_threshold_events (%d events)\n', numel(s));

g = csvread(fullfile('golden', 'zscore.csv'), 1, 0);
z = rolling_zscore(x, 30);
assert(all(isnan(z(1:29))), 'first w-1 z values must be NaN');
assert(max(abs(z(g(:, 1)) - g(:, 2))) < 1e-6, 'rolling z-score differs');
fprintf('PASS rolling_zscore\n');
