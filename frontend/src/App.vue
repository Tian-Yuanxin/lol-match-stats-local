<template>
  <div class="layout">
    <nav class="nav">
      <RouterLink to="/">总览</RouterLink>
      <RouterLink to="/users">玩家管理</RouterLink>
      <RouterLink to="/sync">同步战绩</RouterLink>
      <RouterLink to="/personal">个人数据</RouterLink>
      <RouterLink to="/rankings">排行榜</RouterLink>
      <RouterLink to="/heroes">英雄分析</RouterLink>
      <RouterLink to="/party">开黑组合</RouterLink>
      <RouterLink to="/battles">战绩列表</RouterLink>
    </nav>
    <RouterView />
  </div>
</template>

<script setup>
</script>
