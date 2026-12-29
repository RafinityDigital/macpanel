<?php
// Read by `macpanel laravel queue`: the failed jobs and the waiting ones of the project in the current folder, as one line of JSON. Uses the project's own classes, so
// it works with every place where Laravel can keep failed jobs. Only reads. No payload and no data of a job: only its class name and the first line of the error.
error_reporting(0);
ini_set('display_errors', '0');
$say = function (array $x) { fwrite(STDOUT, "\nLABQUEUE " . json_encode($x, JSON_INVALID_UTF8_SUBSTITUTE) . "\n"); };
try {
    require getcwd() . '/vendor/autoload.php';
    $app = require getcwd() . '/bootstrap/app.php';
    $app->make(Illuminate\Contracts\Console\Kernel::class)->bootstrap();
    $cfg = $app['config'];
    $conn = (string) $cfg->get('queue.default');
    $out = ['connection' => $conn, 'driver' => (string) $cfg->get("queue.connections.$conn.driver"), 'failed' => [], 'total' => 0, 'waiting' => null, 'error' => '', 'tz' => (string) $cfg->get('app.timezone')];
    try {
        $all = collect($app['queue.failer']->all());
        $out['total'] = $all->count();
        foreach ($all->take(100) as $f) {
            $p = json_decode($f->payload ?? '', true) ?: [];
            $why = str_replace(getcwd() . '/', '', trim(strtok((string) ($f->exception ?? ''), "\n")));
            $out['failed'][] = [
                'id' => (string) ($f->id ?? ''),
                'job' => mb_substr((string) ($p['displayName'] ?? $p['job'] ?? '?'), 0, 160),
                'queue' => mb_substr((string) ($f->queue ?? ''), 0, 60),
                'at' => (int) strtotime((string) ($f->failed_at ?? '')),
                'why' => mb_substr($why, 0, 400),
            ];
        }
    } catch (Throwable $e) {
        $out['error'] = 'failed';
    }
    try {
        $names = array_unique(array_merge([$cfg->get("queue.connections.$conn.queue", 'default') ?: 'default'], array_column($out['failed'], 'queue')));
        $n = 0;
        foreach (array_slice(array_values(array_filter($names, 'is_string')), 0, 10) as $q) {
            $n += (int) $app['queue']->connection()->size($q);
        }
        $out['waiting'] = $n;
    } catch (Throwable $e) {
    }
    $say($out);
} catch (Throwable $e) {
    $say(['error' => 'boot']);
}
