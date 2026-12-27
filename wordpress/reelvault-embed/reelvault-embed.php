<?php
/**
 * Plugin Name: Reelvault Embed
 * Description: Embed Reelvault videos with signed, expiring links. Shortcode: [reelvault id="VIDEO_ID"]
 * Version: 0.1.0
 * License: MIT
 */
if (!defined('ABSPATH')) exit;

add_action('admin_menu', function () {
    add_options_page('Reelvault', 'Reelvault', 'manage_options', 'reelvault', 'reelvault_settings_page');
});
add_action('admin_init', function () {
    register_setting('reelvault', 'reelvault_base_url', ['sanitize_callback' => 'esc_url_raw']);
    register_setting('reelvault', 'reelvault_api_key', ['sanitize_callback' => 'sanitize_text_field']);
    register_setting('reelvault', 'reelvault_ttl', ['sanitize_callback' => 'absint']);
    register_setting('reelvault', 'reelvault_members_only', ['sanitize_callback' => 'absint']);
});

function reelvault_settings_page() { ?>
    <div class="wrap"><h1>Reelvault</h1><form method="post" action="options.php">
    <?php settings_fields('reelvault'); ?>
    <table class="form-table">
      <tr><th>Server URL</th><td><input class="regular-text" name="reelvault_base_url" value="<?php echo esc_attr(get_option('reelvault_base_url')); ?>"></td></tr>
      <tr><th>API key</th><td><input class="regular-text" type="password" name="reelvault_api_key" value="<?php echo esc_attr(get_option('reelvault_api_key')); ?>"></td></tr>
      <tr><th>Link lifetime (seconds)</th><td><input name="reelvault_ttl" value="<?php echo esc_attr(get_option('reelvault_ttl', 3600)); ?>"></td></tr>
      <tr><th>Logged-in users only</th><td><input type="checkbox" name="reelvault_members_only" value="1" <?php checked(get_option('reelvault_members_only'), 1); ?>></td></tr>
    </table><?php submit_button(); ?></form></div>
<?php }

add_shortcode('reelvault', function ($atts) {
    $a = shortcode_atts(['id' => '', 'ratio' => '16:9'], $atts);
    if (!preg_match('/^[A-Za-z0-9_-]{8,40}$/', $a['id'])) return '';
    if (get_option('reelvault_members_only') && !is_user_logged_in()) {
        return '<p class="reelvault-locked">' . esc_html__('Please log in to watch this video.') . '</p>';
    }
    $base = rtrim(get_option('reelvault_base_url'), '/');
    $viewer = is_user_logged_in() ? 'wp-' . get_current_user_id() : '';
    $url = $base . '/v1/videos/' . rawurlencode($a['id']) . '/playback?ttl=' . absint(get_option('reelvault_ttl', 3600)) . '&viewer=' . rawurlencode($viewer);
    $res = wp_remote_post($url, ['headers' => ['Authorization' => 'Bearer ' . get_option('reelvault_api_key')], 'timeout' => 8]);
    if (is_wp_error($res) || wp_remote_retrieve_response_code($res) !== 200) {
        return '<p class="reelvault-error">' . esc_html__('Video is not available right now.') . '</p>';
    }
    $data = json_decode(wp_remote_retrieve_body($res), true);
    [$w, $h] = array_map('absint', explode(':', $a['ratio'] . ':'));
    $pad = ($w && $h) ? ($h / $w * 100) : 56.25;
    return '<div style="position:relative;padding-top:' . esc_attr($pad) . '%"><iframe src="' . esc_url($data['embed_url']) .
        '" style="position:absolute;inset:0;width:100%;height:100%;border:0" allow="fullscreen; picture-in-picture" allowfullscreen loading="lazy"></iframe></div>';
});
